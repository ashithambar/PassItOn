from sqlalchemy import inspect, text

from app.models import db


def upgrade_schema():
    inspector = inspect(db.engine)
    table_names = set(inspector.get_table_names())

    if 'listings' in table_names:
        listing_columns = {column['name'] for column in inspector.get_columns('listings')}
        if 'listing_type' not in listing_columns:
            db.session.execute(text(
                "ALTER TABLE listings ADD COLUMN listing_type "
                "VARCHAR(20) NOT NULL DEFAULT 'buy'"
            ))

        db.session.execute(text(
            "UPDATE listings SET listing_type = CASE "
            "WHEN listing_type IN ('borrow', 'borrow_only') THEN 'borrow' "
            "ELSE 'buy' END "
            "WHERE listing_type IS NULL OR listing_type NOT IN ('buy', 'borrow')"
        ))
    db.session.commit()

    db.create_all()
    table_names = set(inspect(db.engine).get_table_names())

    if 'orders' not in table_names:
        return

    from app.models import HandoverRecord, Order
    from app.utils import generate_handover_qr

    if 'reviews' in table_names:
        review_index_names = {
            index['name'] for index in inspect(db.engine).get_indexes('reviews')
        }
        if 'uq_reviews_order_reviewer' not in review_index_names:
            db.session.execute(text(
                "CREATE UNIQUE INDEX uq_reviews_order_reviewer "
                "ON reviews (order_id, reviewer_id)"
            ))

    legacy_active_orders = Order.query.filter(
        Order.payment_method != 'cash',
        Order.status.in_([
            'accepted', 'payment_pending', 'payment_completed', 'payment_confirmed'
        ])
    ).all()
    for order in legacy_active_orders:
        order.payment_method = 'cash'
        order.status = 'handover_pending'
        order.listing.status = 'reserved'
        if not order.handover:
            token, qr_path = generate_handover_qr(order.order_number)
            db.session.add(HandoverRecord(
                order_id=order.id,
                token=token,
                qr_image_path=qr_path
            ))

    db.session.execute(text(
        "UPDATE orders SET payment_method = 'cash' "
        "WHERE payment_method IS NULL OR payment_method != 'cash'"
    ))
    if 'payments' in table_names:
        db.session.execute(text(
            "UPDATE payments SET payment_method = 'cash' "
            "WHERE payment_method IS NULL OR payment_method != 'cash'"
        ))
    db.session.commit()
