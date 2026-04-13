import os
import sys
from datetime import datetime

from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate


if getattr(sys, "frozen", False):
    # Запуск из собранного EXE — берём папку рядом с exe
    BASE_DIR = os.path.dirname(sys.executable)
else:
    # Обычный запуск python app.py — папка проекта
    BASE_DIR = os.path.abspath(os.path.dirname(__file__))

DB_PATH = os.path.join(BASE_DIR, "dostavka.db")


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "change-me-in-production"
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{DB_PATH}"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    db.init_app(app)
    migrate.init_app(app, db)

    register_routes(app)

    return app


db = SQLAlchemy()
migrate = Migrate()


class Client(db.Model):
    __tablename__ = "clients"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)
    phone = db.Column(db.String(50), nullable=True)
    email = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    shipments = db.relationship("Shipment", back_populates="client")


class Driver(db.Model):
    __tablename__ = "drivers"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(255), nullable=False)
    phone = db.Column(db.String(50), nullable=True)
    license_number = db.Column(db.String(100), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    routes = db.relationship("Route", back_populates="driver")


class Vehicle(db.Model):
    __tablename__ = "vehicles"

    id = db.Column(db.Integer, primary_key=True)
    plate_number = db.Column(db.String(50), nullable=False, unique=True)
    model = db.Column(db.String(120), nullable=True)
    capacity_kg = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    routes = db.relationship("Route", back_populates="vehicle")


class Route(db.Model):
    __tablename__ = "routes"

    id = db.Column(db.Integer, primary_key=True)
    origin_city = db.Column(db.String(120), nullable=False)
    destination_city = db.Column(db.String(120), nullable=False)
    planned_departure = db.Column(db.DateTime, nullable=True)
    planned_arrival = db.Column(db.DateTime, nullable=True)
    driver_id = db.Column(db.Integer, db.ForeignKey("drivers.id"), nullable=True)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicles.id"), nullable=True)

    driver = db.relationship("Driver", back_populates="routes")
    vehicle = db.relationship("Vehicle", back_populates="routes")
    shipments = db.relationship("Shipment", back_populates="route")


class ShipmentStatus:
    NEW = "new"
    IN_TRANSIT = "in_transit"
    DELIVERED = "delivered"
    CANCELED = "canceled"

    CHOICES = [NEW, IN_TRANSIT, DELIVERED, CANCELED]


class Shipment(db.Model):
    __tablename__ = "shipments"

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id"), nullable=False)
    route_id = db.Column(db.Integer, db.ForeignKey("routes.id"), nullable=True)
    cargo_description = db.Column(db.String(500), nullable=False)
    weight_kg = db.Column(db.Float, nullable=True)
    volume_m3 = db.Column(db.Float, nullable=True)
    pickup_address = db.Column(db.String(255), nullable=False)
    delivery_address = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(50), default=ShipmentStatus.NEW)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    client = db.relationship("Client", back_populates="shipments")
    route = db.relationship("Route", back_populates="shipments")


def register_routes(app: Flask) -> None:
    @app.route("/")
    def index():
        status = request.args.get("status")
        city = request.args.get("city")

        query = Shipment.query.join(Client)

        if status and status in ShipmentStatus.CHOICES:
            query = query.filter(Shipment.status == status)

        if city:
            query = query.filter(
                (Shipment.pickup_address.ilike(f"%{city}%"))
                | (Shipment.delivery_address.ilike(f"%{city}%"))
            )

        shipments = query.order_by(Shipment.created_at.desc()).all()
        return render_template(
            "index.html",
            shipments=shipments,
            statuses=ShipmentStatus.CHOICES,
            selected_status=status,
            selected_city=city or "",
        )

    @app.route("/shipments/new", methods=["GET", "POST"])
    def create_shipment():
        clients = Client.query.order_by(Client.name).all()

        if request.method == "POST":
            client_name = request.form.get("client_name", "").strip()
            client_id = request.form.get("client_id")
            cargo_description = request.form.get("cargo_description", "").strip()
            weight_kg = request.form.get("weight_kg") or None
            volume_m3 = request.form.get("volume_m3") or None
            pickup_address = request.form.get("pickup_address", "").strip()
            delivery_address = request.form.get("delivery_address", "").strip()

            if not cargo_description or not pickup_address or not delivery_address:
                flash("Заполните обязательные поля.", "danger")
                return redirect(url_for("create_shipment"))

            if client_id:
                client = Client.query.get(int(client_id))
            elif client_name:
                client = Client(name=client_name)
                db.session.add(client)
                db.session.flush()
            else:
                flash("Укажите клиента или введите новое имя клиента.", "danger")
                return redirect(url_for("create_shipment"))

            shipment = Shipment(
                client_id=client.id,
                cargo_description=cargo_description,
                weight_kg=float(weight_kg) if weight_kg else None,
                volume_m3=float(volume_m3) if volume_m3 else None,
                pickup_address=pickup_address,
                delivery_address=delivery_address,
            )
            db.session.add(shipment)
            db.session.commit()

            flash("Заявка на доставку создана.", "success")
            return redirect(url_for("index"))

        return render_template("shipment_form.html", clients=clients)

    @app.route("/shipments/<int:shipment_id>", methods=["GET", "POST"])
    def shipment_detail(shipment_id: int):
        shipment = Shipment.query.get_or_404(shipment_id)
        if request.method == "POST":
            status = request.form.get("status")
            if status in ShipmentStatus.CHOICES:
                shipment.status = status
                db.session.commit()
                flash("Статус обновлён.", "success")
            return redirect(url_for("shipment_detail", shipment_id=shipment.id))

        return render_template(
            "shipment_detail.html",
            shipment=shipment,
            statuses=ShipmentStatus.CHOICES,
        )

    @app.route("/clients")
    def clients_list():
        clients = Client.query.order_by(Client.created_at.desc()).all()
        return render_template("clients.html", clients=clients)


app = create_app()


if __name__ == "__main__":
    with app.app_context():
        if not os.path.exists(DB_PATH):
            db.create_all()
    app.run(debug=True)

