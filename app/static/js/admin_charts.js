// PassItOn – Admin Analytics with Chart.js

document.addEventListener('DOMContentLoaded', function () {
    const categoryCanvas = document.getElementById('chart-categories');
    const ordersCanvas = document.getElementById('chart-orders');
    const conditionsCanvas = document.getElementById('chart-conditions');

    if (!categoryCanvas && !ordersCanvas) return;

    const campusPalette = ['#176B63', '#8DA7A0', '#D6A84F', '#6C8793', '#C68770'];
    Chart.defaults.color = '#253330';

    fetch('/admin/api/stats')
        .then(res => res.json())
        .then(data => {
            // 1. Categories Chart (Doughnut)
            if (categoryCanvas && data.categories) {
                new Chart(categoryCanvas, {
                    type: 'doughnut',
                    data: {
                        labels: data.categories.labels,
                        datasets: [{
                            data: data.categories.counts,
                            backgroundColor: data.categories.labels.map((_, index) => campusPalette[index % campusPalette.length]),
                            borderWidth: 2,
                            borderColor: '#F7F9F8'
                        }]
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: {
                            legend: {
                                position: 'right',
                                labels: { boxWidth: 12, font: { size: 11 } }
                            }
                        }
                    }
                });
            }

            // 2. Orders Status Chart (Bar)
            if (ordersCanvas && data.orders) {
                new Chart(ordersCanvas, {
                    type: 'bar',
                    data: {
                        labels: data.orders.labels,
                        datasets: [{
                            label: 'Orders Count',
                            data: data.orders.counts,
                            backgroundColor: data.orders.labels.map(label => {
                                const status = label.toLowerCase();
                                if (status.includes('complete')) return '#198754';
                                if (status.includes('cancel') || status.includes('reject')) return '#DC3545';
                                if (status.includes('pending') || status.includes('request sent')) return '#FFC107';
                                return '#0D6EFD';
                            }),
                            borderRadius: 6
                        }]
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        scales: {
                            y: {
                                beginAtZero: true,
                                ticks: { stepSize: 1 }
                            }
                        },
                        plugins: {
                            legend: { display: false }
                        }
                    }
                });
            }

            // 3. Item Conditions Chart (Pie)
            if (conditionsCanvas && data.conditions) {
                new Chart(conditionsCanvas, {
                    type: 'pie',
                    data: {
                        labels: data.conditions.labels,
                        datasets: [{
                            data: data.conditions.counts,
                            backgroundColor: data.conditions.labels.map((_, index) => campusPalette[index % campusPalette.length]),
                            borderWidth: 2,
                            borderColor: '#F7F9F8'
                        }]
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: {
                            legend: {
                                position: 'bottom',
                                labels: { boxWidth: 12, font: { size: 11 } }
                            }
                        }
                    }
                });
            }
        })
        .catch(err => console.error("Error loading admin chart data:", err));
});
