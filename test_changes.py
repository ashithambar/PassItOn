import re
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from app import create_app
from app.config import Config
from app.migrations import upgrade_schema
from app.models import BorrowRequest, Category, HandoverRecord, Listing, Notification, Order, Payment, Review, User, db
from sqlalchemy.orm import configure_mappers


class TestConfig(Config):
    SECRET_KEY = "test-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False


class ListingSetupTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

        with self.app.app_context():
            db.create_all()
            admin = User(
                name="Test Administrator",
                email="admin@example.com",
                phone="1234567890",
                department="Administration",
                year_semester="Administration",
                college="Test Campus",
                role="admin",
            )
            admin.set_password("test-password")
            db.session.add(admin)
            db.session.commit()

        self.client.post(
            "/auth/login",
            data={"email": "admin@example.com", "password": "test-password"},
        )

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def homepage_category_count(self, slug):
        response = self.client.get("/")
        card_pattern = (
            rb'<a href="[^"]*category='
            + re.escape(slug.encode())
            + rb'" class="category-card">(.*?)</a>'
        )
        card = re.search(card_pattern, response.data, re.DOTALL)
        self.assertIsNotNone(card, f"Homepage category card for {slug} was not rendered")
        count = re.search(rb"(\d+) items", card.group(1))
        self.assertIsNotNone(count, f"Homepage category count for {slug} was not rendered")
        return int(count.group(1))

    def test_homepage_actions_are_buy_sell_borrow(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        hero = re.search(rb'<section class="hero-banner.*?</section>', response.data, re.DOTALL)
        self.assertIsNotNone(hero)
        hero = hero.group(0)
        self.assertIn(b'href="/listings/buy"', hero)
        self.assertIn(b'href="/listings/create"', hero)
        self.assertIn(b'href="/borrow/"', hero)
        self.assertIn(b">Buy", hero)
        self.assertIn(b">Sell", hero)
        self.assertIn(b">Borrow", hero)
        self.assertNotIn(b"Explore Items", hero)
        self.assertNotIn(b"Post an Item", hero)
        self.assertNotIn(b"Borrow something", hero)

    def test_dashboard_explore_action_is_replaced_by_buy_sell_borrow(self):
        response = self.client.get("/dashboard/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'href="/listings/buy"', response.data)
        self.assertIn(b'href="/listings/create"', response.data)
        self.assertIn(b'href="/borrow/"', response.data)
        self.assertIn(b">Buy</a>", response.data)
        self.assertIn(b">Sell</a>", response.data)
        self.assertIn(b">Borrow</a>", response.data)
        self.assertNotIn(b"Explore Campus Items", response.data)
        self.assertEqual(response.data.count(b" dashboard-marketplace-action\">"), 3)

        nav = re.search(rb"<nav\b.*?</nav>", response.data, re.DOTALL).group(0)
        self.assertNotIn(b'href="/listings/buy"', nav)
        self.assertNotIn(b'href="/listings/create"', nav)
        self.assertNotIn(b'href="/borrow/"', nav)

        stylesheet = self.client.get("/static/css/style.css").get_data(as_text=True)
        self.assertIn(
            ".dashboard-marketplace-actions > a.dashboard-marketplace-action", stylesheet
        )
        self.assertIn("border-radius: 6px;", stylesheet)
        self.assertIn("flex: 0 0 76px;", stylesheet)
        self.assertIn("width: 76px;", stylesheet)
        self.assertIn("height: 38px;", stylesheet)

    def create_buyer(self, email="buyer@example.com"):
        buyer = User(
            name="Test Buyer",
            email=email,
            phone="0987654321",
            department="Engineering",
            year_semester="Year 1",
            college="Test Campus",
            role="student",
        )
        buyer.set_password("buyer-password")
        db.session.add(buyer)
        return buyer

    def test_mapper_configuration_and_marketplace_routes(self):
        configure_mappers()
        with self.app.app_context():
            category = Category(name="Calculators", slug="calculators", icon="bi-calculator")
            buyer = User(
                name="Test Buyer",
                email="buyer@example.com",
                phone="0987654321",
                department="Engineering",
                year_semester="Year 1",
                college="Test Campus",
                role="student",
            )
            buyer.set_password("buyer-password")
            db.session.add_all([category, buyer])
            db.session.flush()
            seller = User.query.filter_by(email="admin@example.com").one()
            listing = Listing(
                seller_id=seller.id,
                category_id=category.id,
                title="Route Test Calculator",
                description="A working scientific calculator for route tests.",
                condition="Good",
                price=250,
                location="Campus Library",
                listing_type="borrow",
                status="available",
            )
            db.session.add(listing)
            db.session.flush()
            order = Order(
                order_number="ORD-ROUTE-TEST",
                listing_id=listing.id,
                buyer_id=buyer.id,
                seller_id=seller.id,
                payment_method="cash",
                status="rejected",
            )
            db.session.add(order)
            db.session.commit()
            listing_id = listing.id
            order_id = order.id

        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/listings/buy").status_code, 200)
        self.assertEqual(self.client.get("/borrow/").status_code, 200)
        self.assertEqual(self.client.get("/dashboard/my-listings").status_code, 200)
        self.assertEqual(self.client.get("/borrow/requests").status_code, 200)

        self.client.get("/auth/logout")
        self.client.post(
            "/auth/login",
            data={"email": "buyer@example.com", "password": "buyer-password"},
        )
        self.assertEqual(self.client.get("/dashboard/my-listings").status_code, 200)
        self.assertEqual(self.client.get("/borrow/my").status_code, 200)
        self.assertEqual(self.client.get(f"/borrow/request/{listing_id}").status_code, 200)
        self.assertEqual(self.client.get(f"/orders/request/{listing_id}").status_code, 302)
        self.assertEqual(self.client.get(f"/orders/{order_id}").status_code, 200)

    def test_buy_request_accepts_available_items_and_rejects_sold_items(self):
        with self.app.app_context():
            category = Category(name="Books", slug="books", icon="bi-book")
            buyer = self.create_buyer()
            db.session.add(category)
            db.session.flush()
            seller = User.query.filter_by(email="admin@example.com").one()
            available = Listing(
                seller_id=seller.id,
                category_id=category.id,
                title="Available Book",
                description="A textbook available for purchase on campus.",
                condition="Good",
                price=100,
                location="Campus Library",
                listing_type="buy",
                status="available",
            )
            sold = Listing(
                seller_id=seller.id,
                category_id=category.id,
                title="Sold Book",
                description="A textbook that has already been sold.",
                condition="Used",
                price=50,
                location="Campus Library",
                listing_type="buy",
                status="sold",
            )
            db.session.add_all([available, sold])
            db.session.commit()
            available_id = available.id
            sold_id = sold.id
            buyer_id = buyer.id

        self.client.get("/auth/logout")
        self.client.post("/auth/login", data={"email": "buyer@example.com", "password": "buyer-password"})
        response = self.client.post(
            f"/orders/request/{available_id}",
            data={"notes": "Meet at the library"},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Your request has been submitted", response.data)
        with self.app.app_context():
            order = Order.query.filter_by(listing_id=available_id, buyer_id=buyer_id).one()
            self.assertEqual(order.status, "request_sent")
            self.assertEqual(order.payment_method, "cash")
            self.assertIsNone(order.payment)
            self.assertEqual(order.listing.status, "available")

        sold_response = self.client.get(f"/orders/request/{sold_id}")
        self.assertEqual(sold_response.status_code, 302)
        with self.app.app_context():
            self.assertEqual(Order.query.filter_by(listing_id=sold_id).count(), 0)

    def test_borrow_request_acceptance_exclusion_and_return_workflow(self):
        with self.app.app_context():
            category = Category(name="Lab Tools", slug="lab-tools", icon="bi-tools")
            buyer = self.create_buyer()
            db.session.add(category)
            db.session.flush()
            seller = User.query.filter_by(email="admin@example.com").one()
            listing = Listing(
                seller_id=seller.id,
                category_id=category.id,
                title="Borrowable Meter",
                description="A lab meter available for temporary borrowing.",
                condition="Good",
                price=0,
                location="Engineering Lab",
                listing_type="borrow",
                status="available",
            )
            db.session.add(listing)
            db.session.commit()
            listing_id = listing.id
            buyer_id = buyer.id

        self.client.get("/auth/logout")
        self.client.post("/auth/login", data={"email": "buyer@example.com", "password": "buyer-password"})
        start = date.today() + timedelta(days=1)
        end = start + timedelta(days=3)
        response = self.client.post(
            f"/borrow/request/{listing_id}",
            data={"start_date": start.isoformat(), "expected_return_date": end.isoformat()},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Your borrowing request was sent", response.data)
        with self.app.app_context():
            borrow_request = BorrowRequest.query.filter_by(listing_id=listing_id).one()
            request_id = borrow_request.id
            self.assertEqual(borrow_request.status, "pending")
            self.assertEqual(borrow_request.active_listing_id, listing_id)
            self.assertEqual(borrow_request.listing.status, "reserved")
            self.assertTrue(Notification.query.filter_by(
                user_id=borrow_request.owner_id,
                notification_type="borrow_request"
            ).first())

        unauthorized = self.client.post(f"/borrow/requests/{request_id}/accept")
        self.assertEqual(unauthorized.status_code, 403)

        self.client.get("/auth/logout")
        self.client.post("/auth/login", data={"email": "admin@example.com", "password": "test-password"})
        dashboard = self.client.get("/dashboard/")
        owner_requests = self.client.get("/borrow/requests")
        self.assertIn(b"Incoming Borrow Requests", dashboard.data)
        self.assertIn(b"Borrowable Meter", dashboard.data)
        self.assertIn(b"Borrowable Meter", owner_requests.data)
        accepted = self.client.post(f"/borrow/requests/{request_id}/accept", follow_redirects=True)
        self.assertEqual(accepted.status_code, 200)
        with self.app.app_context():
            self.assertEqual(db.session.get(BorrowRequest, request_id).status, "approved")
            self.assertTrue(Notification.query.filter_by(
                user_id=buyer_id,
                notification_type="borrow_approved"
            ).first())

        handed_over = self.client.post(f"/borrow/requests/{request_id}/mark-borrowed", follow_redirects=True)
        self.assertEqual(handed_over.status_code, 200)
        with self.app.app_context():
            borrow_request = db.session.get(BorrowRequest, request_id)
            self.assertEqual(borrow_request.status, "borrowed")
            self.assertEqual(borrow_request.listing.status, "borrowed")
            self.assertTrue(Notification.query.filter_by(
                user_id=buyer_id,
                notification_type="borrowed"
            ).first())

        self.client.get("/auth/logout")
        self.client.post(
            "/auth/login",
            data={"email": "buyer@example.com", "password": "buyer-password"},
        )
        second_response = self.client.get(f"/borrow/request/{listing_id}")
        self.assertEqual(second_response.status_code, 302)
        with self.app.app_context():
            self.assertEqual(BorrowRequest.query.filter_by(listing_id=listing_id).count(), 1)

        return_requested = self.client.post(
            f"/borrow/requests/{request_id}/request-return",
            follow_redirects=True,
        )
        self.assertEqual(return_requested.status_code, 200)
        with self.app.app_context():
            self.assertTrue(Notification.query.filter_by(
                user_id=borrow_request.owner_id,
                notification_type="borrow_return_requested"
            ).first())
        self.client.get("/auth/logout")
        self.client.post("/auth/login", data={"email": "admin@example.com", "password": "test-password"})
        returned = self.client.post(
            f"/borrow/requests/{request_id}/confirm-return",
            follow_redirects=True,
        )
        self.assertEqual(returned.status_code, 200)
        with self.app.app_context():
            borrow_request = db.session.get(BorrowRequest, request_id)
            self.assertEqual(borrow_request.status, "returned")
            self.assertIsNone(borrow_request.active_listing_id)
            self.assertEqual(borrow_request.listing.status, "available")
            self.assertNotEqual(borrow_request.listing.status, "sold")
            self.assertTrue(Notification.query.filter_by(
                user_id=buyer_id,
                notification_type="borrow_returned"
            ).first())

        with self.app.app_context():
            rejected_listing = Listing(
                seller_id=User.query.filter_by(email="admin@example.com").one().id,
                category_id=Category.query.filter_by(slug="lab-tools").one().id,
                title="Rejected Borrow Item",
                description="A second item used to test request rejection.",
                condition="Good",
                price=0,
                location="Engineering Lab",
                listing_type="borrow",
                status="available",
            )
            db.session.add(rejected_listing)
            db.session.commit()
            rejected_listing_id = rejected_listing.id
        self.client.get("/auth/logout")
        self.client.post("/auth/login", data={"email": "buyer@example.com", "password": "buyer-password"})
        self.client.post(
            f"/borrow/request/{rejected_listing_id}",
            data={"start_date": start.isoformat(), "expected_return_date": end.isoformat()},
        )
        with self.app.app_context():
            rejected_request_id = BorrowRequest.query.filter_by(listing_id=rejected_listing_id).one().id
        self.client.get("/auth/logout")
        self.client.post("/auth/login", data={"email": "admin@example.com", "password": "test-password"})
        rejected = self.client.post(
            f"/borrow/requests/{rejected_request_id}/reject",
            follow_redirects=True,
        )
        self.assertEqual(rejected.status_code, 200)
        with self.app.app_context():
            rejected_request = db.session.get(BorrowRequest, rejected_request_id)
            self.assertEqual(rejected_request.status, "rejected")
            self.assertIsNone(rejected_request.active_listing_id)
            self.assertEqual(rejected_request.listing.status, "available")
            self.assertTrue(Notification.query.filter_by(
                user_id=buyer_id,
                notification_type="borrow_rejected"
            ).first())

    def test_empty_store_and_missing_category_state(self):
        home = self.client.get("/")
        browse = self.client.get("/listings/")
        sell = self.client.get("/listings/create")

        self.assertEqual(home.status_code, 200)
        self.assertIn(b"0</div>", home.data)
        self.assertNotIn(b"25+", home.data)
        self.assertIn(b"No campus listings available right now.", home.data)
        self.assertIn(b"Showing 0 verified items", browse.data)
        self.assertIn(b'id="category_id" disabled', sell.data)
        self.assertIn(b"No categories available", sell.data)
        self.assertIn(b"Manage categories", sell.data)
        self.assertRegex(sell.data, re.compile(rb'<button[^>]*disabled[^>]*>'))

    def test_admin_category_is_selectable_and_saved_on_new_listing(self):
        admin_listings = self.client.get("/admin/listings")
        self.assertIn(b"Add Product", admin_listings.data)

        category_response = self.client.post(
            "/admin/categories",
            data={
                "name": "Calculators",
                "icon": "bi-calculator",
                "description": "Scientific calculators",
            },
            follow_redirects=True,
        )
        self.assertEqual(category_response.status_code, 200)
        self.assertIn(b"Calculators", category_response.data)

        duplicate_response = self.client.post(
            "/admin/categories",
            data={
                "name": "calculators",
                "icon": "bi-calculator",
                "description": "Duplicate should be rejected",
            },
            follow_redirects=True,
        )
        self.assertIn(b"already exists", duplicate_response.data)

        with self.app.app_context():
            category = Category.query.filter_by(slug="calculators").one()
            self.assertEqual(Category.query.count(), 1)
            category_id = category.id

        form_page = self.client.get("/listings/create")
        self.assertIn(b'<select class="form-select" id="category_id"', form_page.data)
        self.assertIn(b'value="' + str(category_id).encode() + b'">Calculators</option>', form_page.data)

        response = self.client.post(
            "/listings/create",
            data={
                "title": "Campus Calculator",
                "category_id": str(category_id),
                "listing_type": "buy",
                "description": "A working scientific calculator for campus use.",
                "condition": "Good",
                "price": "250",
                "original_price": "",
                "item_age_months": "0",
                "location": "Campus Library",
                "contact_info": "1234567890",
                "extra_details": "",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Campus Calculator", response.data)
        self.assertIn(b"Calculators", response.data)

        with self.app.app_context():
            listing = Listing.query.filter_by(title="Campus Calculator").one()
            self.assertEqual(listing.category_id, category_id)
            self.assertEqual(listing.category.name, "Calculators")

        browse = self.client.get("/listings/")
        self.assertIn(b"Campus Calculator", browse.data)

    def test_listing_type_is_required_and_items_are_exclusive_to_their_page(self):
        with self.app.app_context():
            category = Category(name="Books", slug="books", icon="bi-book")
            db.session.add(category)
            db.session.commit()
            category_id = category.id

        base_data = {
            "title": "Selection Test Item",
            "category_id": str(category_id),
            "description": "A test item for the buy and borrow listing choices.",
            "condition": "Good",
            "price": "25",
            "location": "Campus Library",
        }

        form_page = self.client.get("/listings/create")
        self.assertIn(b"How do you want to list this item?", form_page.data)
        self.assertIn(b"The item is available for purchase.", form_page.data)
        self.assertIn(b"The item is available for temporary borrowing.", form_page.data)

        missing_type = self.client.post(
            "/listings/create",
            data=base_data,
        )
        self.assertEqual(missing_type.status_code, 200)
        with self.app.app_context():
            self.assertIsNone(Listing.query.filter_by(title="Selection Test Item").first())

        invalid_type_data = dict(base_data, listing_type="sell_and_borrow")
        invalid_type = self.client.post("/listings/create", data=invalid_type_data)
        self.assertEqual(invalid_type.status_code, 200)
        with self.app.app_context():
            self.assertIsNone(Listing.query.filter_by(title="Selection Test Item").first())

        buy_data = dict(base_data, listing_type="buy", title="Buy-only Test Item")
        buy_response = self.client.post("/listings/create", data=buy_data, follow_redirects=True)
        self.assertEqual(buy_response.status_code, 200)

        borrow_data = dict(base_data, listing_type="borrow", title="Borrow-only Test Item")
        borrow_response = self.client.post("/listings/create", data=borrow_data, follow_redirects=True)
        self.assertEqual(borrow_response.status_code, 200)

        with self.app.app_context():
            buy_item = Listing.query.filter_by(title="Buy-only Test Item").one()
            borrow_item = Listing.query.filter_by(title="Borrow-only Test Item").one()
            self.assertEqual(buy_item.listing_type, "buy")
            self.assertEqual(borrow_item.listing_type, "borrow")

        buy_page = self.client.get("/listings/buy")
        borrow_page = self.client.get("/borrow/")
        self.assertIn(b"Buy-only Test Item", buy_page.data)
        self.assertNotIn(b"Borrow-only Test Item", buy_page.data)
        self.assertNotIn(b"Buy-only Test Item", borrow_page.data)
        self.assertIn(b"Borrow-only Test Item", borrow_page.data)
        self.assertIn(b"\xe2\x82\xb925", borrow_page.data)

    def test_listing_type_migration_normalizes_legacy_and_invalid_values(self):
        with self.app.app_context():
            category = Category(name="Migration Items", slug="migration-items", icon="bi-box")
            db.session.add(category)
            db.session.flush()
            seller_id = User.query.filter_by(email="admin@example.com").one().id
            listings = [
                Listing(
                    seller_id=seller_id,
                    category_id=category.id,
                    title=f"Legacy Item {listing_type}",
                    description="A listing type migration test item.",
                    condition="Good",
                    price=10,
                    location="Campus Library",
                    listing_type=listing_type,
                )
                for listing_type in ("sell_only", "borrow_only", "sell_and_borrow", "invalid")
            ]
            db.session.add_all(listings)
            db.session.commit()

            upgrade_schema()
            normalized = {
                listing.title: listing.listing_type
                for listing in Listing.query.filter(Listing.category_id == category.id).all()
            }

        self.assertEqual(normalized["Legacy Item sell_only"], "buy")
        self.assertEqual(normalized["Legacy Item borrow_only"], "borrow")
        self.assertEqual(normalized["Legacy Item sell_and_borrow"], "buy")
        self.assertEqual(normalized["Legacy Item invalid"], "buy")

    def test_payment_migration_converts_legacy_orders_to_cash_on_delivery(self):
        with self.app.app_context():
            category = Category(name="Order Migration", slug="order-migration", icon="bi-box")
            buyer = self.create_buyer()
            db.session.add(category)
            db.session.flush()
            seller = User.query.filter_by(email="admin@example.com").one()
            listing = Listing(
                seller_id=seller.id,
                category_id=category.id,
                title="Legacy Order Item",
                description="An item for the payment method migration test.",
                condition="Good",
                price=100,
                location="Campus Library",
                listing_type="buy",
                status="reserved",
            )
            db.session.add(listing)
            db.session.flush()
            order = Order(
                order_number="ORD-LEGACY-PAYMENT",
                listing_id=listing.id,
                buyer_id=buyer.id,
                seller_id=seller.id,
                payment_method="upi",
                status="payment_pending",
            )
            db.session.add(order)
            db.session.flush()
            payment = Payment(
                order_id=order.id,
                buyer_id=buyer.id,
                seller_id=seller.id,
                amount=listing.price,
                payment_method="upi",
                status="pending",
            )
            db.session.add(payment)
            db.session.commit()
            order_id = order.id

            with patch("app.utils.generate_handover_qr", return_value=("legacy-token", "uploads/handover_qrs/legacy.png")):
                upgrade_schema()

            order = db.session.get(Order, order_id)
            self.assertEqual(order.payment_method, "cash")
            self.assertEqual(order.status, "handover_pending")
            self.assertIsNotNone(order.handover)
            self.assertEqual(order.payment.payment_method, "cash")

    def test_cash_on_delivery_order_and_handover_flow(self):
        with self.app.app_context():
            category = Category(name="COD Items", slug="cod-items", icon="bi-box")
            buyer = self.create_buyer()
            db.session.add(category)
            db.session.flush()
            seller = User.query.filter_by(email="admin@example.com").one()
            listing = Listing(
                seller_id=seller.id,
                category_id=category.id,
                title="Cash on Delivery Item",
                description="An item for the complete Cash on Delivery order flow.",
                condition="Good",
                price=100,
                location="Campus Library",
                listing_type="buy",
                status="available",
            )
            db.session.add(listing)
            db.session.commit()
            listing_id = listing.id
            buyer_id = buyer.id

        self.client.get("/auth/logout")
        self.client.post("/auth/login", data={"email": "buyer@example.com", "password": "buyer-password"})
        checkout = self.client.get(f"/orders/request/{listing_id}")
        self.assertIn(b"Payment Method: Cash on Delivery", checkout.data)
        response = self.client.post(
            f"/orders/request/{listing_id}",
            data={"notes": "Meet at the library"},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Payment Method: Cash on Delivery", response.data)

        with self.app.app_context():
            order = Order.query.filter_by(listing_id=listing_id, buyer_id=buyer_id).one()
            self.assertEqual(order.payment_method, "cash")
            self.assertEqual(order.status, "request_sent")
            self.assertIsNone(order.payment)
            order_id = order.id

        self.client.get("/auth/logout")
        self.client.post("/auth/login", data={"email": "admin@example.com", "password": "test-password"})
        with patch("app.routes.orders.generate_handover_qr", return_value=("cod-token", "uploads/handover_qrs/cod.png")):
            accepted = self.client.post(f"/orders/{order_id}/accept", follow_redirects=True)
        self.assertEqual(accepted.status_code, 200)

        with self.app.app_context():
            order = db.session.get(Order, order_id)
            self.assertEqual(order.status, "handover_pending")
            self.assertIsNotNone(order.handover)

        completed = self.client.post(
            f"/orders/{order_id}/verify-handover",
            data={"token": "cod-token"},
            follow_redirects=True,
        )
        self.assertEqual(completed.status_code, 200)
        with self.app.app_context():
            order = db.session.get(Order, order_id)
            self.assertEqual(order.status, "completed")
            self.assertEqual(order.listing.status, "sold")

        removed_payment_endpoint = self.client.post(f"/orders/{order_id}/submit-payment")
        self.assertEqual(removed_payment_endpoint.status_code, 404)

    def test_smart_price_validation_and_default_avatar(self):
        with self.app.app_context():
            category = Category(name="Books", slug="books", icon="bi-book")
            db.session.add(category)
            db.session.commit()
            category_id = category.id

        valid = self.client.get(
            f"/listings/api/smart-price?category_id={category_id}&condition=Good&original_price=1000&item_age_months=2"
        )
        self.assertEqual(valid.status_code, 200)
        self.assertGreater(valid.get_json()["suggested_price"], 0)

        missing = self.client.get("/listings/api/smart-price")
        self.assertEqual(missing.status_code, 400)
        self.assertIn("category", missing.get_json()["error"].lower())

        invalid = self.client.get("/listings/api/smart-price?category_id=999")
        self.assertEqual(invalid.status_code, 400)

        avatar = self.client.get("/static/default_avatar.png")
        self.assertEqual(avatar.status_code, 200)
        self.assertEqual(avatar.mimetype, "image/png")
        avatar.close()

    def test_admin_can_edit_and_delete_categories(self):
        created = self.client.post(
            "/admin/categories",
            data={"name": "Lab Tools", "icon": "bi-tools", "description": ""},
        )
        self.assertEqual(created.status_code, 302)

        with self.app.app_context():
            category_id = Category.query.filter_by(slug="lab-tools").one().id

        edited = self.client.post(
            f"/admin/categories/{category_id}/edit",
            data={
                "name": "Laboratory Tools",
                "icon": "bi-tools",
                "description": "Campus lab equipment",
            },
        )
        self.assertEqual(edited.status_code, 302)

        with self.app.app_context():
            category = Category.query.filter_by(slug="laboratory-tools").one()
            self.assertEqual(category.name, "Laboratory Tools")

        deleted = self.client.post(f"/admin/categories/{category_id}/delete")
        self.assertEqual(deleted.status_code, 302)

        with self.app.app_context():
            self.assertIsNone(db.session.get(Category, category_id))

    def test_admin_navigation_keeps_management_pages_in_panel(self):
        with self.app.app_context():
            category = Category(name="Admin Nav", slug="admin-nav", icon="bi-tag")
            db.session.add(category)
            db.session.commit()
            category_id = category.id

        pages = (
            "/admin/",
            "/admin/users",
            "/admin/listings",
            "/admin/transactions",
            "/admin/categories",
            f"/admin/categories/{category_id}/edit",
            "/admin/reports",
        )
        for path in pages:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"Admin Console", response.data)
                for href in (
                    b'href="/admin/"',
                    b'href="/admin/users"',
                    b'href="/admin/listings"',
                    b'href="/admin/transactions"',
                    b'href="/admin/categories"',
                    b'href="/admin/reports"',
                ):
                    self.assertIn(href, response.data)

    def test_only_buyer_can_review_verified_handover_once(self):
        with self.app.app_context():
            category = Category(name="Review Items", slug="review-items", icon="bi-tag")
            buyer = self.create_buyer()
            db.session.add(category)
            db.session.flush()
            seller = User.query.filter_by(email="admin@example.com").one()
            listing = Listing(
                seller_id=seller.id,
                category_id=category.id,
                title="Reviewed Item",
                description="Item for buyer-only review testing.",
                condition="Good",
                price=100,
                location="Campus",
                listing_type="buy",
                status="sold",
            )
            order = Order(
                order_number="ORD-REVIEW-TEST",
                listing=listing,
                buyer=buyer,
                seller_id=seller.id,
                payment_method="cash",
                status="completed",
            )
            order.handover = HandoverRecord(
                token="verified-review-token",
                qr_image_path="handover_qrs/review.png",
                is_used=True,
            )
            db.session.add(order)
            db.session.commit()
            order_id = order.id
            buyer_id = buyer.id
            seller_id = seller.id

        seller_response = self.client.post(
            f"/orders/{order_id}/review",
            data={"rating": "5", "comment": "Seller must not rate."},
        )
        self.assertEqual(seller_response.status_code, 403)

        self.client.get("/auth/logout")
        self.client.post(
            "/auth/login",
            data={"email": "buyer@example.com", "password": "buyer-password"},
        )
        review_page = self.client.get(f"/orders/{order_id}/review")
        self.assertEqual(review_page.status_code, 200)
        submitted = self.client.post(
            f"/orders/{order_id}/review",
            data={"rating": "4", "comment": "Verified handover and item as described."},
            follow_redirects=True,
        )
        self.assertEqual(submitted.status_code, 200)
        self.assertIn(b"Thank you for your rating", submitted.data)

        duplicate = self.client.post(
            f"/orders/{order_id}/review",
            data={"rating": "1", "comment": "Duplicate review attempt."},
            follow_redirects=True,
        )
        self.assertEqual(duplicate.status_code, 200)
        with self.app.app_context():
            review = Review.query.filter_by(order_id=order_id, reviewer_id=buyer_id).one()
            self.assertEqual(review.reviewee_id, seller_id)
            self.assertEqual(review.role, "buyer_to_seller")
            self.assertEqual(review.rating, 4)
            self.assertEqual(Review.query.filter_by(order_id=order_id).count(), 1)

        with self.app.app_context():
            unverified_order = Order(
                order_number="ORD-REVIEW-UNVERIFIED",
                listing=Listing(
                    seller_id=seller_id,
                    category_id=Category.query.filter_by(slug="review-items").one().id,
                    title="Unverified Item",
                    description="No completed QR handover.",
                    condition="Good",
                    price=50,
                    location="Campus",
                    listing_type="buy",
                    status="reserved",
                ),
                buyer_id=buyer_id,
                seller_id=seller_id,
                payment_method="cash",
                status="completed",
            )
            db.session.add(unverified_order)
            db.session.commit()
            unverified_id = unverified_order.id

        blocked = self.client.get(f"/orders/{unverified_id}/review", follow_redirects=True)
        self.assertEqual(blocked.status_code, 200)
        self.assertIn(b"Reviews can only be submitted after the order is completed", blocked.data)

    def test_available_listing_count_tracks_category_and_status_changes(self):
        with self.app.app_context():
            calculators = Category(name="Calculators", slug="calculators", icon="bi-calculator")
            books = Category(name="Books", slug="books", icon="bi-book")
            db.session.add_all([calculators, books])
            db.session.commit()
            calculator_id = calculators.id
            books_id = books.id

        response = self.client.post(
            "/listings/create",
            data={
                "title": "Unsold Calculator",
                "category_id": str(calculator_id),
                "listing_type": "buy",
                "description": "A working scientific calculator.",
                "condition": "Good",
                "price": "250",
                "original_price": "",
                "item_age_months": "0",
                "location": "Campus Library",
                "contact_info": "1234567890",
                "extra_details": "",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)

        with self.app.app_context():
            listing = Listing.query.filter_by(title="Unsold Calculator").one()
            self.assertEqual(listing.status, "available")
            self.assertEqual(listing.category_id, calculator_id)
            listing_id = listing.id

        my_listings = self.client.get("/dashboard/my-listings")
        self.assertIn(b"Unsold Calculator", my_listings.data)
        self.assertIn(b'badge-status-available">Available', my_listings.data)
        self.assertEqual(self.homepage_category_count("calculators"), 1)

        with self.app.app_context():
            listing = db.session.get(Listing, listing_id)
            listing.category_id = books_id
            db.session.commit()
        self.assertEqual(self.homepage_category_count("calculators"), 0)
        self.assertEqual(self.homepage_category_count("books"), 1)

        with self.app.app_context():
            listing = db.session.get(Listing, listing_id)
            listing.status = "reserved"
            db.session.commit()
        self.assertEqual(self.homepage_category_count("books"), 0)

        with self.app.app_context():
            listing = db.session.get(Listing, listing_id)
            listing.status = "sold"
            db.session.commit()
        self.assertEqual(self.homepage_category_count("books"), 0)

        with self.app.app_context():
            listing = db.session.get(Listing, listing_id)
            listing.status = "deleted"
            db.session.commit()
        self.assertEqual(self.homepage_category_count("books"), 0)

    def test_listing_cannot_be_marked_sold_without_verified_handover(self):
        with self.app.app_context():
            category = Category(name="Calculators", slug="calculators", icon="bi-calculator")
            db.session.add(category)
            db.session.commit()
            category_id = category.id

        self.client.post(
            "/listings/create",
            data={
                "title": "Pending Sale Calculator",
                "category_id": str(category_id),
                "listing_type": "buy",
                "description": "A working scientific calculator.",
                "condition": "Good",
                "price": "250",
                "original_price": "",
                "item_age_months": "0",
                "location": "Campus Library",
                "contact_info": "1234567890",
                "extra_details": "",
            },
        )

        with self.app.app_context():
            listing = Listing.query.filter_by(title="Pending Sale Calculator").one()
            listing_id = listing.id

        rejected = self.client.post(
            f"/listings/{listing_id}/mark-sold",
            follow_redirects=True,
        )
        self.assertEqual(rejected.status_code, 200)
        self.assertIn(b"completed, verified handover", rejected.data)
        with self.app.app_context():
            self.assertEqual(db.session.get(Listing, listing_id).status, "available")

        with self.app.app_context():
            buyer = User(
                name="Test Buyer",
                email="buyer@example.com",
                phone="0987654321",
                department="Engineering",
                year_semester="Year 1",
                college="Test Campus",
                role="student",
            )
            buyer.set_password("buyer-password")
            listing = db.session.get(Listing, listing_id)
            listing.status = "reserved"
            order = Order(
                order_number="ORD-VERIFIED-TEST",
                listing_id=listing_id,
                buyer=buyer,
                seller_id=listing.seller_id,
                payment_method="cash",
                status="handover_pending",
            )
            order.handover = HandoverRecord(
                token="verified-handover-test-token",
                qr_image_path="handover_qrs/test.png",
            )
            db.session.add(order)
            db.session.commit()
            order_id = order.id

        rejected_code = self.client.post(
            f"/orders/{order_id}/verify-handover",
            data={"token": "wrong-code"},
            follow_redirects=True,
        )
        self.assertIn(b"Invalid security code", rejected_code.data)
        with self.app.app_context():
            order = db.session.get(Order, order_id)
            self.assertEqual(order.status, "handover_pending")
            self.assertFalse(order.handover.is_used)

        completed = self.client.post(
            f"/orders/{order_id}/verify-handover",
            data={"token": "verified-handover-test-token"},
            follow_redirects=True,
        )
        self.assertEqual(completed.status_code, 200)
        with self.app.app_context():
            order = db.session.get(Order, order_id)
            self.assertEqual(order.status, "completed")
            self.assertTrue(order.handover.is_used)
            self.assertEqual(order.listing.status, "sold")


if __name__ == "__main__":
    unittest.main()
