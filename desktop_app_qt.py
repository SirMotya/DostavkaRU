"""
Десктоп‑клиент DostavkaRU на PySide6 (Qt).

Требуется установить:
    pip install PySide6
"""

from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import Qt, QPropertyAnimation, QPoint, QEasingCurve, QRect, QVariantAnimation, Property, QTimer
from PySide6.QtGui import QFont, QColor, QPalette, QPainter, QBrush, QPen, QPainterPath
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QGroupBox,
    QFormLayout,
    QLineEdit,
    QComboBox,
    QPushButton,
    QMessageBox,
    QFrame,
    QLabel,
    QStackedLayout,
)
from PySide6.QtWebEngineWidgets import QWebEngineView

from app import (
    create_app,
    db,
    Client,
    Shipment,
    ShipmentStatus,
)


STATUS_LABELS = {
    ShipmentStatus.NEW: "Новая",
    ShipmentStatus.IN_TRANSIT: "В пути",
    ShipmentStatus.DELIVERED: "Доставлена",
    ShipmentStatus.CANCELED: "Отменена",
}

LABEL_TO_STATUS = {label: code for code, label in STATUS_LABELS.items()}

# Список городов, доступных для выбора в заявке и отображаемых на карте
CITY_CHOICES = [
    "Москва",
    "Санкт‑Петербург",
    "Казань",
    "Нижний Новгород",
    "Екатеринбург",
    "Новосибирск",
    "Самара",
    "Ростов‑на‑Дону",
    "Сочи",
    "Волгоград",
]

CITY_COORDS = {
    "Москва": (55.7558, 37.6176),
    "Санкт‑Петербург": (59.9343, 30.3351),
    "Казань": (55.7961, 49.1064),
    "Нижний Новгород": (56.2965, 43.9361),
    "Екатеринбург": (56.8389, 60.6057),
    "Новосибирск": (55.0084, 82.9357),
    "Самара": (53.1959, 50.1000),
    "Ростов‑на‑Дону": (47.2357, 39.7015),
    "Сочи": (43.5855, 39.7231),
    "Волгоград": (48.7080, 44.5133),
}

MAP_HTML = """
<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"/>
  <style>
    html, body, #map { width: 100%; height: 100%; margin: 0; padding: 0; background: #e5f2ff; }
    .city-label { font: 600 12px Segoe UI, sans-serif; color: #1f2937; text-shadow: 0 0 2px #fff; }
  </style>
</head>
<body>
  <div id="map"></div>
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <script>
    const cityCoords = {
      "Москва": [55.7558, 37.6176],
      "Санкт‑Петербург": [59.9343, 30.3351],
      "Казань": [55.7961, 49.1064],
      "Нижний Новгород": [56.2965, 43.9361],
      "Екатеринбург": [56.8389, 60.6057],
      "Новосибирск": [55.0084, 82.9357],
      "Самара": [53.1959, 50.1000],
      "Ростов‑на‑Дону": [47.2357, 39.7015],
      "Сочи": [43.5855, 39.7231],
      "Волгоград": [48.7080, 44.5133]
    };

    const map = L.map("map", { zoomControl: true, attributionControl: true }).setView([55.8, 49.5], 4);
    map.attributionControl.setPrefix(false); // убираем кликабельный "Leaflet"
    const tileProviders = [
      {
        url: "https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png",
        opts: { subdomains: "abcd", maxZoom: 20, attribution: "Карта: OpenStreetMap, CARTO" }
      },
      {
        url: "https://{s}.tile.openstreetmap.fr/hot/{z}/{x}/{y}.png",
        opts: { subdomains: "abc", maxZoom: 19, attribution: "Карта: OpenStreetMap HOT" }
      },
      {
        url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        opts: { maxZoom: 19, attribution: "Карта: OpenStreetMap" }
      }
    ];
    let providerIndex = 0;
    let tileLayer = null;
    let tileErrors = 0;
    let switchLock = false;

    function mountTileLayer(index) {
      if (tileLayer) map.removeLayer(tileLayer);
      providerIndex = index % tileProviders.length;
      const provider = tileProviders[providerIndex];
      tileLayer = L.tileLayer(provider.url, provider.opts).addTo(map);
      tileErrors = 0;
      switchLock = false;

      tileLayer.on("tileerror", function() {
        tileErrors += 1;
        if (tileErrors >= 3 && !switchLock) {
          switchLock = true;
          const next = (providerIndex + 1) % tileProviders.length;
          setTimeout(() => mountTileLayer(next), 200);
        }
      });
    }
    mountTileLayer(0);

    Object.entries(cityCoords).forEach(([name, ll]) => {
      L.circleMarker(ll, { radius: 5, color: "#ea580c", fillColor: "#f97316", fillOpacity: 1, weight: 1 }).addTo(map);
      L.marker(ll, {
        icon: L.divIcon({ className: "city-label", html: name, iconSize: [120, 18], iconAnchor: [-6, -8] })
      }).addTo(map);
    });

    let routeLine = null;
    let moveMarker = null;
    let animFrame = null;

    function clearRoute() {
      if (routeLine) { map.removeLayer(routeLine); routeLine = null; }
      if (moveMarker) { map.removeLayer(moveMarker); moveMarker = null; }
      if (animFrame) { cancelAnimationFrame(animFrame); animFrame = null; }
    }

    function makeArc(start, end, steps = 100) {
      const pts = [];
      const [lat1, lon1] = start;
      const [lat2, lon2] = end;
      const midLat = (lat1 + lat2) / 2 + Math.max(1.2, Math.abs(lon2 - lon1) * 0.04);
      const midLon = (lon1 + lon2) / 2;
      for (let i = 0; i <= steps; i++) {
        const t = i / steps;
        const omt = 1 - t;
        const lat = omt * omt * lat1 + 2 * omt * t * midLat + t * t * lat2;
        const lon = omt * omt * lon1 + 2 * omt * t * midLon + t * t * lon2;
        pts.push([lat, lon]);
      }
      return pts;
    }

    function animateRoute(fromCity, toCity) {
      clearRoute();
      if (!cityCoords[fromCity] || !cityCoords[toCity] || fromCity === toCity) return;
      const pts = makeArc(cityCoords[fromCity], cityCoords[toCity], 120);
      routeLine = L.polyline([], { color: "#16a34a", weight: 5, opacity: 0.95 }).addTo(map);
      moveMarker = L.circleMarker(pts[0], { radius: 6, color: "#f59e0b", fillColor: "#fbbf24", fillOpacity: 1, weight: 2 }).addTo(map);
      map.fitBounds(L.latLngBounds([cityCoords[fromCity], cityCoords[toCity]]).pad(0.6), { animate: true, duration: 0.6 });

      let i = 0;
      function step() {
        i += 2;
        const sub = pts.slice(0, Math.min(i, pts.length));
        routeLine.setLatLngs(sub);
        moveMarker.setLatLng(sub[sub.length - 1]);
        if (i < pts.length) animFrame = requestAnimationFrame(step);
      }
      step();
    }

    window.setRoute = animateRoute;
    window.clearRoute = clearRoute;
  </script>
</body>
</html>
"""


# Инициализируем контекст Flask/SQLAlchemy, но веб‑сервер не запускаем
flask_app = create_app()
app_ctx = flask_app.app_context()
app_ctx.push()


def get_or_create_client(name: str) -> Client:
    name = name.strip()
    client = Client.query.filter_by(name=name).first()
    if client:
        return client
    client = Client(name=name)
    db.session.add(client)
    db.session.commit()
    return client


class MapWidget(QWidget):
    """
    Оффлайн‑карта с географически более реалистичным расположением городов.
    Поддерживает:
    - перетаскивание ЛКМ,
    - zoom колесиком,
    - анимированный маршрут по дуге между городами.
    """

    # Границы карты (европейская часть + часть Сибири)
    MIN_LON = 26.0
    MAX_LON = 92.0
    MIN_LAT = 41.0
    MAX_LAT = 61.5
    WORLD_W = 1800.0
    WORLD_H = 980.0

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._offset = QPoint(110, 50)
        self._last_pos: QPoint | None = None
        self._scale = 1.0
        self.setMinimumHeight(240)
        self.setMouseTracking(True)

        # Реальные (приближенные) координаты городов: (lat, lon)
        self._cities_geo: dict[str, tuple[float, float]] = {
            "Москва": (55.7558, 37.6176),
            "Санкт‑Петербург": (59.9343, 30.3351),
            "Казань": (55.7961, 49.1064),
            "Нижний Новгород": (56.2965, 43.9361),
            "Екатеринбург": (56.8389, 60.6057),
            "Новосибирск": (55.0084, 82.9357),
            "Самара": (53.1959, 50.1000),
            "Ростов‑на‑Дону": (47.2357, 39.7015),
            "Сочи": (43.5855, 39.7231),
            "Волгоград": (48.7080, 44.5133),
        }

        self._aliases = {
            "москва": "Москва",
            "санкт-петербург": "Санкт‑Петербург",
            "санкт‑петербург": "Санкт‑Петербург",
            "петербург": "Санкт‑Петербург",
            "спб": "Санкт‑Петербург",
            "казань": "Казань",
            "нижний новгород": "Нижний Новгород",
            "нижний": "Нижний Новгород",
            "екатеринбург": "Екатеринбург",
            "новосибирск": "Новосибирск",
            "самара": "Самара",
            "ростов-на-дону": "Ростов‑на‑Дону",
            "ростов‑на‑дону": "Ростов‑на‑Дону",
            "ростов": "Ростов‑на‑Дону",
            "сочи": "Сочи",
            "волгоград": "Волгоград",
        }

        self._route_from: str | None = None
        self._route_to: str | None = None
        self._route_progress = 1.0
        self._route_anim = QPropertyAnimation(self, b"routeProgress")
        self._route_anim.setDuration(900)
        self._route_anim.setEasingCurve(QEasingCurve.InOutCubic)

    # ---------- projection ----------
    def _geo_to_world(self, lat: float, lon: float) -> tuple[float, float]:
        # X: linear by longitude
        x = (lon - self.MIN_LON) / (self.MAX_LON - self.MIN_LON) * self.WORLD_W
        # Y: pseudo mercator to make north/south spacing more realistic
        def merc_y(phi: float) -> float:
            rad = math.radians(phi)
            return math.log(math.tan(math.pi / 4 + rad / 2))

        y_max = merc_y(self.MAX_LAT)
        y_min = merc_y(self.MIN_LAT)
        y_val = merc_y(lat)
        y = (y_max - y_val) / (y_max - y_min) * self.WORLD_H
        return x, y

    def _world_to_screen(self, wx: float, wy: float) -> QPoint:
        sx = int((wx + self._offset.x()) * self._scale)
        sy = int((wy + self._offset.y()) * self._scale)
        return QPoint(sx, sy)

    # ---------- interaction ----------
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._last_pos = event.pos()
            self.setCursor(Qt.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._last_pos is not None and event.buttons() & Qt.LeftButton:
            delta = event.pos() - self._last_pos
            self._offset += QPoint(int(delta.x() / self._scale), int(delta.y() / self._scale))
            self._last_pos = event.pos()
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._last_pos = None
            self.setCursor(Qt.ArrowCursor)
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            return
        old = self._scale
        factor = 1.15 if delta > 0 else 1 / 1.15
        self._scale = max(0.6, min(3.2, old * factor))
        self.update()

    # ---------- animation property ----------
    def getRouteProgress(self) -> float:
        return self._route_progress

    def setRouteProgress(self, value: float) -> None:
        self._route_progress = float(value)
        self.update()

    routeProgress = Property(float, getRouteProgress, setRouteProgress)

    # ---------- route logic ----------
    def _normalize_city(self, text: str) -> str | None:
        low = text.lower().strip()
        for k, city in self._aliases.items():
            if k in low:
                return city
        return None

    def set_route_from_addresses(self, from_addr: str, to_addr: str) -> None:
        from_city = self._normalize_city(from_addr)
        to_city = self._normalize_city(to_addr)
        if not from_city or not to_city or from_city == to_city:
            self._route_from = None
            self._route_to = None
            self.update()
            return

        self._route_from = from_city
        self._route_to = to_city
        self._route_anim.stop()
        self._route_anim.setStartValue(0.0)
        self._route_anim.setEndValue(1.0)
        self._route_anim.start()

    def _route_points(self) -> tuple[QPoint, QPoint, QPoint]:
        if not self._route_from or not self._route_to:
            return QPoint(), QPoint(), QPoint()
        lat1, lon1 = self._cities_geo[self._route_from]
        lat2, lon2 = self._cities_geo[self._route_to]
        x1, y1 = self._geo_to_world(lat1, lon1)
        x2, y2 = self._geo_to_world(lat2, lon2)

        # Контрольная точка дуги (чуть "к северу"), чтобы путь был не прямой
        mx = (x1 + x2) / 2
        my = (y1 + y2) / 2
        bend = 60 + abs(x2 - x1) * 0.05
        cx = mx
        cy = my - bend

        return (
            self._world_to_screen(x1, y1),
            self._world_to_screen(cx, cy),
            self._world_to_screen(x2, y2),
        )

    # ---------- drawing ----------
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        # фон суши
        p.fillRect(self.rect(), QColor("#B7E4C7"))

        # реки (декоративно, но географично)
        p.setPen(QPen(QColor("#7CC8F5"), 3))
        rivers = [
            ((59.5, 31.0), (56.0, 37.0), (49.0, 45.0)),   # Волга верх/средняя
            ((56.0, 59.0), (55.3, 64.0), (56.0, 69.0)),   # Обь запад
            ((48.0, 44.8), (46.8, 44.3), (45.6, 43.6)),   # Дон низовье
        ]
        for a, b, c in rivers:
            ax, ay = self._geo_to_world(*a)
            bx, by = self._geo_to_world(*b)
            cx, cy = self._geo_to_world(*c)
            path = QPainterPath(self._world_to_screen(ax, ay))
            path.quadTo(self._world_to_screen(bx, by), self._world_to_screen(cx, cy))
            p.drawPath(path)

        # магистрали (тонкие)
        p.setPen(QPen(QColor(60, 60, 60, 90), 1))
        roads = [
            ("Москва", "Санкт‑Петербург"),
            ("Москва", "Казань"),
            ("Москва", "Нижний Новгород"),
            ("Москва", "Ростов‑на‑Дону"),
            ("Казань", "Екатеринбург"),
            ("Екатеринбург", "Новосибирск"),
            ("Самара", "Волгоград"),
            ("Ростов‑на‑Дону", "Сочи"),
        ]
        for c1, c2 in roads:
            x1, y1 = self._geo_to_world(*self._cities_geo[c1])
            x2, y2 = self._geo_to_world(*self._cities_geo[c2])
            p1 = self._world_to_screen(x1, y1)
            p2 = self._world_to_screen(x2, y2)
            path = QPainterPath(p1)
            ctrl = QPoint((p1.x() + p2.x()) // 2, min(p1.y(), p2.y()) - 24)
            path.quadTo(ctrl, p2)
            p.drawPath(path)

        # анимируемый активный маршрут
        if self._route_from and self._route_to:
            start, ctrl, end = self._route_points()
            route_path = QPainterPath(start)
            route_path.quadTo(ctrl, end)

            # рисуем частично по прогрессу
            steps = 120
            progress = max(0.0, min(1.0, self._route_progress))
            count = max(2, int(steps * progress))
            poly = [route_path.pointAtPercent(i / steps) for i in range(count)]
            pen = QPen(QColor("#16A34A"), 5)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            for i in range(len(poly) - 1):
                p.drawLine(poly[i], poly[i + 1])

            # маркер движения
            pos = route_path.pointAtPercent(progress)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#FBBF24"))
            p.drawEllipse(pos, 7, 7)

        # города
        p.setFont(QFont("Segoe UI", 9, QFont.Bold))
        for city, (lat, lon) in self._cities_geo.items():
            wx, wy = self._geo_to_world(lat, lon)
            sp = self._world_to_screen(wx, wy)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#F97316"))
            p.drawEllipse(sp, 5, 5)
            p.setPen(QColor("#111827"))
            p.drawText(sp + QPoint(8, -6), city)


class HybridMapWidget(QWidget):
    """Онлайн‑карта (OSM) с автоматическим fallback на оффлайн‑карту."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._stack = QStackedLayout(self)
        self._stack.setContentsMargins(0, 0, 0, 0)

        self.web = QWebEngineView()
        self.offline = MapWidget()

        self._stack.addWidget(self.web)
        self._stack.addWidget(self.offline)
        self._stack.setCurrentWidget(self.web)

        self.web.setHtml(MAP_HTML)
        self.web.loadFinished.connect(self._on_web_load_finished)

    def _on_web_load_finished(self, ok: bool) -> None:
        # setHtml может вернуться ok=True даже если внешние ресурсы не загрузились,
        # поэтому дополнительно проверяем наличие Leaflet (window.L).
        if not ok:
            self._stack.setCurrentWidget(self.offline)
            return

        def after_check(has_leaflet: bool) -> None:
            if has_leaflet:
                self._stack.setCurrentWidget(self.web)
            else:
                self._stack.setCurrentWidget(self.offline)

        # Даем JS чуть времени, затем проверяем.
        def do_check() -> None:
            self.web.page().runJavaScript(
                "typeof L !== 'undefined' && typeof window.setRoute === 'function';",
                after_check,
            )

        QTimer.singleShot(250, do_check)

    def set_route(self, from_addr: str, to_addr: str) -> None:
        """Показывает маршрут на активной карте (онлайн/оффлайн)."""
        if self._stack.currentWidget() is self.web:
            # Онлайн
            from_city = self._normalize_city_name(from_addr)
            to_city = self._normalize_city_name(to_addr)
            if not from_city or not to_city or from_city == to_city:
                self.web.page().runJavaScript("window.clearRoute && window.clearRoute();")
            else:
                js = f"window.setRoute && window.setRoute('{from_city}', '{to_city}');"
                self.web.page().runJavaScript(js)
        else:
            # Оффлайн
            self.offline.set_route_from_addresses(from_addr, to_addr)

    @staticmethod
    def _normalize_city_name(text: str) -> str | None:
        low = text.lower().strip()
        aliases = {
            "москва": "Москва",
            "санкт-петербург": "Санкт‑Петербург",
            "санкт‑петербург": "Санкт‑Петербург",
            "петербург": "Санкт‑Петербург",
            "спб": "Санкт‑Петербург",
            "казань": "Казань",
            "нижний новгород": "Нижний Новгород",
            "нижний": "Нижний Новгород",
            "екатеринбург": "Екатеринбург",
            "новосибирск": "Новосибирск",
            "самара": "Самара",
            "ростов-на-дону": "Ростов‑на‑Дону",
            "ростов‑на‑дону": "Ростов‑на‑Дону",
            "ростов": "Ростов‑на‑Дону",
            "сочи": "Сочи",
            "волгоград": "Волгоград",
        }
        for key, city in aliases.items():
            if key in low:
                return city
        return None


class ThemeTransitionOverlay(QWidget):
    """Overlay виджет для плавного переключения темы с расширяющимся кругом."""
    
    def __init__(self, parent: QWidget, start_point: QPoint, target_color: QColor, 
                 new_theme_is_dark: bool, main_window) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.start_point = start_point
        self.target_color = target_color
        self._radius = 0.0
        self.max_radius = 0.0
        self.new_theme_is_dark = new_theme_is_dark
        self.main_window = main_window
        self.theme_changed = False
        
        # Вычисляем максимальный радиус (диагональ окна)
        self.max_radius = float(int((parent.width() ** 2 + parent.height() ** 2) ** 0.5) + 100)
        
        # Устанавливаем размер overlay на весь родительский виджет
        self.setGeometry(0, 0, parent.width(), parent.height())
        
        # Устанавливаем прозрачный фон
        self.setStyleSheet("background: transparent;")
        
        # Анимация радиуса используя QPropertyAnimation с правильным свойством
        self.animation = QPropertyAnimation(self, b"radius")
        self.animation.setDuration(600)  # 600 мс
        self.animation.setEasingCurve(QEasingCurve.InOutCubic)
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(self.max_radius)
        
        self.animation.finished.connect(self._on_animation_finished)
    
    def get_radius(self) -> float:
        """Возвращает текущий радиус (для QPropertyAnimation)."""
        return self._radius
    
    def set_radius(self, value: float) -> None:
        """Устанавливает радиус круга (для QPropertyAnimation)."""
        self._radius = float(value)
        
        # Меняем тему когда круг расширился на 50%
        if not self.theme_changed and self._radius >= self.max_radius * 0.5:
            self.theme_changed = True
            self.main_window.is_dark_theme = self.new_theme_is_dark
            self.main_window._apply_theme()
            self.main_window._update_all_styles()
        
        self.update()  # Перерисовываем виджет
    
    # Регистрируем свойство для QPropertyAnimation
    radius = Property(float, get_radius, set_radius)
    
    def paintEvent(self, event) -> None:
        """Рисует расширяющийся круг."""
        if self._radius <= 0:
            return
            
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        
        # Полупрозрачный цвет для плавного перехода
        color = QColor(self.target_color)
        # Низкая непрозрачность, чтобы текст и элементы интерфейса не пропадали
        color.setAlpha(140)
        painter.setBrush(QBrush(color))
        painter.setPen(Qt.NoPen)
        
        # Рисуем круг от начальной точки
        rect = QRect(
            int(self.start_point.x() - self._radius),
            int(self.start_point.y() - self._radius),
            int(self._radius * 2),
            int(self._radius * 2)
        )
        painter.drawEllipse(rect)
    
    def resizeEvent(self, event) -> None:
        """Обновляет размер overlay при изменении размера родителя."""
        if self.parent():
            self.setGeometry(0, 0, self.parent().width(), self.parent().height())
            # Пересчитываем максимальный радиус
            self.max_radius = float(int((self.width() ** 2 + self.height() ** 2) ** 0.5) + 100)
            # Обновляем конечное значение анимации
            if self.animation.state() == QPropertyAnimation.Running:
                self.animation.setEndValue(self.max_radius)
        super().resizeEvent(event)
    
    def start_animation(self) -> None:
        """Запускает анимацию расширения круга."""
        # Показываем виджет поверх всех элементов
        self.show()
        self.raise_()
        # Запускаем анимацию
        self.animation.start()
    
    def _on_animation_finished(self) -> None:
        """Вызывается когда анимация завершена."""
        self.hide()
        self.deleteLater()


class DostavkaWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("DostavkaRU — учёт заявок (Qt)")
        self.resize(1200, 720)
        
        # Текущая тема (False = светлая, True = темная)
        self.is_dark_theme = False
        
        self._init_palette()
        self._init_fonts()

        self.table: QTableWidget
        self.client_edit: QLineEdit
        self.cargo_edit: QLineEdit
        self.from_edit: QLineEdit
        self.to_edit: QLineEdit
        self.weight_edit: QLineEdit
        self.volume_edit: QLineEdit
        self.status_combo: QComboBox
        self.theme_btn: QPushButton
        self.toggle_list_btn: QPushButton
        self.header_label: QLabel
        self.subtitle_label: QLabel
        self.table_group: QGroupBox
        self.form_group: QGroupBox
        self.status_box: QGroupBox
        self.map_widget: HybridMapWidget

        self._build_ui()
        self._load_shipments()

    # ---------- Внешний вид ----------
    def _init_palette(self) -> None:
        """Инициализация палитры - будет обновлена при переключении темы."""
        self._apply_theme()
    
    def _apply_theme(self) -> None:
        """Применяет текущую тему (светлую или темную)."""
        palette = self.palette()
        
        if self.is_dark_theme:
            # Темная тема
            palette.setColor(QPalette.Window, QColor("#1A1A1A"))
            palette.setColor(QPalette.Base, QColor("#2D2D2D"))
            palette.setColor(QPalette.AlternateBase, QColor("#252525"))
            palette.setColor(QPalette.Text, QColor("#E5E5E5"))
            palette.setColor(QPalette.WindowText, QColor("#E5E5E5"))
            palette.setColor(QPalette.Button, QColor("#4A90E2"))
            palette.setColor(QPalette.ButtonText, QColor("#FFFFFF"))
            palette.setColor(QPalette.Highlight, QColor("#3A5A7A"))
            palette.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
        else:
            # Светлая тема
            palette.setColor(QPalette.Window, QColor("#F0F2F5"))
            palette.setColor(QPalette.Base, QColor("#FFFFFF"))
            palette.setColor(QPalette.AlternateBase, QColor("#F8F9FA"))
            palette.setColor(QPalette.Text, QColor("#1A1A1A"))
            palette.setColor(QPalette.WindowText, QColor("#1A1A1A"))
            palette.setColor(QPalette.Button, QColor("#4A90E2"))
            palette.setColor(QPalette.ButtonText, QColor("#FFFFFF"))
            palette.setColor(QPalette.Highlight, QColor("#E3F2FD"))
            palette.setColor(QPalette.HighlightedText, QColor("#1A1A1A"))
        
        self.setPalette(palette)
        # Стили будут обновлены после создания виджетов в _build_ui()

    def _init_fonts(self) -> None:
        self.setFont(QFont("Segoe UI", 9))

    # ---------- Построение UI ----------
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)

        # Установка общего стиля приложения
        self.setStyleSheet("""
            QMainWindow {
                background-color: #F0F2F5;
            }
        """)

        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(20, 20, 20, 20)
        root_layout.setSpacing(16)

        # Заголовок с иконкой и кнопкой переключения темы
        header_widget = QWidget()
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(16)
        
        header_left = QWidget()
        header_left_layout = QVBoxLayout(header_left)
        header_left_layout.setContentsMargins(0, 0, 0, 0)
        header_left_layout.setSpacing(4)
        
        self.header_label = QLabel("📦 DostavkaRU")
        self.header_label.setFont(QFont("Segoe UI", 24, QFont.Bold))
        header_left_layout.addWidget(self.header_label)

        self.subtitle_label = QLabel("Система учёта заявок на доставку")
        self.subtitle_label.setFont(QFont("Segoe UI", 10))
        header_left_layout.addWidget(self.subtitle_label)
        
        header_layout.addWidget(header_left)
        header_layout.addStretch()
        
        # Кнопка переключения темы
        self.theme_btn = QPushButton("🌙 Темная тема")
        self.theme_btn.setCursor(Qt.PointingHandCursor)
        self.theme_btn.setFont(QFont("Segoe UI", 9))
        self.theme_btn.clicked.connect(self._toggle_theme)
        header_layout.addWidget(self.theme_btn)

        # Кнопка скрытия/отображения списка заявок
        self.toggle_list_btn = QPushButton("⯈ Скрыть список")
        self.toggle_list_btn.setCursor(Qt.PointingHandCursor)
        self.toggle_list_btn.setFont(QFont("Segoe UI", 9))
        self.toggle_list_btn.clicked.connect(self._toggle_list_panel)
        header_layout.addWidget(self.toggle_list_btn)
        
        root_layout.addWidget(header_widget)

        # Основная область: таблица + форма
        main_layout = QHBoxLayout()
        main_layout.setSpacing(12)
        root_layout.addLayout(main_layout, stretch=1)

        # Левая часть: таблица заявок
        self.table_group = QGroupBox("📋 Список заявок")
        self.table_group.setFont(QFont("Segoe UI", 11, QFont.Bold))
        main_layout.addWidget(self.table_group, stretch=2)

        table_layout = QVBoxLayout(self.table_group)
        table_layout.setContentsMargins(12, 20, 12, 12)
        table_layout.setSpacing(8)

        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(
            ["ID", "Клиент", "Груз", "Откуда", "Куда", "Статус"]
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._on_row_selected)
        table_layout.addWidget(self.table)

        # Правая часть: карта + форма
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(12)
        main_layout.addWidget(right_panel, stretch=3)

        # Группа с картой
        map_group = QGroupBox("🗺 Карта маршрутов")
        map_group.setFont(QFont("Segoe UI", 11, QFont.Bold))
        map_layout = QVBoxLayout(map_group)
        map_layout.setContentsMargins(8, 16, 8, 8)
        map_layout.setSpacing(4)

        self.map_widget = HybridMapWidget()
        map_layout.addWidget(self.map_widget)
        right_layout.addWidget(map_group, stretch=3)

        # Форма под картой
        self.form_group = QGroupBox("➕ Создать новую заявку")
        self.form_group.setFont(QFont("Segoe UI", 11, QFont.Bold))
        right_layout.addWidget(self.form_group, stretch=2)

        form_layout = QVBoxLayout(self.form_group)
        form_layout.setContentsMargins(16, 24, 16, 16)
        form_layout.setSpacing(14)

        fields_box = QWidget()
        fields_form = QFormLayout(fields_box)
        fields_form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        fields_form.setFormAlignment(Qt.AlignLeft | Qt.AlignTop)
        fields_form.setHorizontalSpacing(12)
        fields_form.setVerticalSpacing(10)

        self.client_edit = QLineEdit()
        self.cargo_edit = QLineEdit()
        self.from_edit = QComboBox()
        self.to_edit = QComboBox()
        self.weight_edit = QLineEdit()
        self.volume_edit = QLineEdit()

        # Заполняем города в комбобоксы
        self.from_edit.addItems(CITY_CHOICES)
        self.to_edit.addItems(CITY_CHOICES)

        for widget in [
            self.client_edit,
            self.cargo_edit,
            self.weight_edit,
            self.volume_edit,
        ]:
            widget.setPlaceholderText("")
            widget.setMinimumWidth(240)

        self.client_label = QLabel("Клиент *")
        fields_form.addRow(self.client_label, self.client_edit)
        
        self.cargo_label = QLabel("Описание груза *")
        fields_form.addRow(self.cargo_label, self.cargo_edit)
        
        self.from_label = QLabel("Адрес сбора *")
        fields_form.addRow(self.from_label, self.from_edit)
        
        self.to_label = QLabel("Адрес доставки *")
        fields_form.addRow(self.to_label, self.to_edit)
        
        self.weight_label = QLabel("Вес, кг")
        fields_form.addRow(self.weight_label, self.weight_edit)
        
        self.volume_label = QLabel("Объём, м³")
        fields_form.addRow(self.volume_label, self.volume_edit)

        form_layout.addWidget(fields_box)

        self.add_btn = QPushButton("✨ Создать заявку")
        self.add_btn.setCursor(Qt.PointingHandCursor)
        self.add_btn.setFont(QFont("Segoe UI", 10, QFont.Bold))
        self.add_btn.clicked.connect(self._on_add_clicked)
        form_layout.addWidget(self.add_btn)

        # Блок статуса
        self.status_line = QFrame()
        self.status_line.setFrameShape(QFrame.HLine)
        self.status_line.setFrameShadow(QFrame.Sunken)
        form_layout.addWidget(self.status_line)

        self.status_box = QGroupBox("🔄 Изменить статус заявки")
        self.status_box.setFont(QFont("Segoe UI", 10, QFont.Bold))
        form_layout.addWidget(self.status_box)

        status_layout = QHBoxLayout(self.status_box)
        status_layout.setSpacing(8)
        
        self.status_combo = QComboBox()
        self.status_combo.addItems([STATUS_LABELS[s] for s in ShipmentStatus.CHOICES])
        status_layout.addWidget(self.status_combo)

        self.status_btn = QPushButton("Обновить")
        self.status_btn.setCursor(Qt.PointingHandCursor)
        self.status_btn.setFont(QFont("Segoe UI", 9, QFont.Bold))
        self.status_btn.clicked.connect(self._on_update_status_clicked)
        status_layout.addWidget(self.status_btn)

        # Заполнитель, чтобы элементы прижимались вверх
        form_layout.addStretch(1)
        
        # Применяем начальную тему
        self._update_all_styles()

    # ---------- Переключение темы ----------
    def _toggle_theme(self) -> None:
        """Переключает между светлой и темной темой с плавной анимацией."""
        # Определяем новую тему
        new_is_dark = not self.is_dark_theme
        
        # Получаем центральный виджет
        central_widget = self.centralWidget()
        
        # Получаем позицию кнопки переключения темы (центр кнопки)
        # Преобразуем координаты кнопки в координаты центрального виджета
        button_center_local = QPoint(
            self.theme_btn.width() // 2,
            self.theme_btn.height() // 2
        )
        button_center = self.theme_btn.mapTo(central_widget, button_center_local)
        
        # Определяем цвет для overlay (цвет новой темы)
        if new_is_dark:
            overlay_color = QColor("#1A1A1A")  # Темная тема
        else:
            overlay_color = QColor("#F0F2F5")  # Светлая тема
        
        # Создаем overlay виджет на центральном виджете
        overlay = ThemeTransitionOverlay(central_widget, button_center, overlay_color, new_is_dark, self)
        
        # После завершения анимации обновляем данные
        def on_finished():
            self._load_shipments()
        
        overlay.animation.finished.connect(on_finished)
        
        # Запускаем анимацию
        overlay.start_animation()

    def _toggle_list_panel(self) -> None:
        """Скрывает/отображает левую панель со списком заявок."""
        visible = self.table_group.isVisible()
        self.table_group.setVisible(not visible)
        if visible:
            self.toggle_list_btn.setText("⯈ Показать список")
        else:
            self.toggle_list_btn.setText("⯇ Скрыть список")

    # Маршрут теперь обновляется через HybridMapWidget.set_route()

    def _update_all_styles(self) -> None:
        """Обновляет все стили в зависимости от текущей темы."""
        # Проверяем, что виджеты уже созданы
        if not hasattr(self, 'header_label'):
            return
        
        if self.is_dark_theme:
            # Темная тема
            bg_color = "#1A1A1A"
            card_color = "#2D2D2D"
            border_color = "#404040"
            text_color = "#E5E5E5"
            text_muted = "#B0B0B0"
            hover_bg = "#3A3A3A"
            selection_bg = "#3A5A7A"
            selection_text = "#FFFFFF"
            
            # Общий фон
            self.setStyleSheet(f"QMainWindow {{ background-color: {bg_color}; }}")
            
            # Заголовок
            self.header_label.setStyleSheet(f"color: {text_color}; margin-bottom: 4px;")
            self.subtitle_label.setStyleSheet(f"color: {text_muted};")
            
            # Кнопка переключения темы
            self.theme_btn.setText("☀️ Светлая тема")
            self.theme_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: #4A5568;
                    color: white;
                    border: none;
                    border-radius: 6px;
                    padding: 8px 16px;
                    font-weight: 600;
                }}
                QPushButton:hover {{
                    background-color: #2D3748;
                }}
            """)
            
            # Группы
            group_style = f"""
                QGroupBox {{
                    font-weight: bold;
                    border: 2px solid {border_color};
                    border-radius: 8px;
                    margin-top: 12px;
                    background: {card_color};
                    padding-top: 12px;
                }}
                QGroupBox::title {{
                    subcontrol-origin: margin;
                    left: 12px;
                    padding: 0 6px;
                    color: {text_color};
                }}
            """
            self.table_group.setStyleSheet(group_style)
            self.form_group.setStyleSheet(group_style)
            
            # Таблица
            self.table.setStyleSheet(f"""
                QTableWidget {{
                    background: {card_color};
                    border: 1px solid {border_color};
                    border-radius: 6px;
                    gridline-color: {border_color};
                    selection-background-color: {selection_bg};
                    selection-color: {selection_text};
                    color: {text_color};
                    font-size: 10pt;
                }}
                QHeaderView::section {{
                    background: linear-gradient(to bottom, #4A5568, #2D3748);
                    color: white;
                    padding: 10px 8px;
                    border: none;
                    border-right: 1px solid #1A202C;
                    font-weight: 600;
                    font-size: 10pt;
                }}
                QHeaderView::section:first {{
                    border-top-left-radius: 6px;
                }}
                QHeaderView::section:last {{
                    border-top-right-radius: 6px;
                    border-right: none;
                }}
                QTableWidget::item {{
                    padding: 4px;
                    border: none;
                    color: {text_color};
                }}
                QTableWidget::item:selected {{
                    background-color: {selection_bg};
                    color: {selection_text};
                }}
                QTableWidget::item:hover:!selected {{
                    background-color: {hover_bg};
                }}
            """)
            
            # Поля ввода
            input_style = f"""
                QLineEdit {{
                    border: 2px solid {border_color};
                    border-radius: 6px;
                    padding: 8px 12px;
                    background: {card_color};
                    color: {text_color};
                    font-size: 10pt;
                    min-height: 20px;
                }}
                QLineEdit:focus {{
                    border: 2px solid #4A90E2;
                    background: #353535;
                }}
                QLineEdit:hover {{
                    border: 2px solid #5A5A5A;
                }}
            """
            for widget in [self.client_edit, self.cargo_edit, self.from_edit, 
                          self.to_edit, self.weight_edit, self.volume_edit]:
                widget.setStyleSheet(input_style)
            
            # Метки
            label_style = f"QLabel {{ color: {text_color}; font-weight: 500; min-width: 120px; }}"
            for label in [self.client_label, self.cargo_label, self.from_label,
                         self.to_label, self.weight_label, self.volume_label]:
                label.setStyleSheet(label_style)
            
            # Комбобоксы (города + статус)
            combo_style = f"""
                QComboBox {{
                    border: 2px solid {border_color};
                    border-radius: 6px;
                    padding: 8px 12px;
                    background: {card_color};
                    color: {text_color};
                    font-size: 10pt;
                    min-width: 150px;
                }}
                QComboBox:hover {{
                    border: 2px solid #5A5A5A;
                }}
                QComboBox:focus {{
                    border: 2px solid #4A90E2;
                }}
                QComboBox::drop-down {{
                    border: none;
                    width: 30px;
                }}
                QComboBox::down-arrow {{
                    image: none;
                    border-left: 5px solid transparent;
                    border-right: 5px solid transparent;
                    border-top: 6px solid {text_muted};
                    margin-right: 8px;
                }}
                QComboBox QAbstractItemView {{
                    background: {card_color};
                    color: {text_color};
                    border: 1px solid {border_color};
                    selection-background-color: {selection_bg};
                    selection-color: {selection_text};
                }}
            """
            for combo in [self.from_edit, self.to_edit, self.status_combo]:
                combo.setStyleSheet(combo_style)
            
            # Кнопки
            self.add_btn.setStyleSheet("""
                QPushButton {
                    background-color: #4A90E2;
                    color: white;
                    border: none;
                    border-radius: 8px;
                    padding: 12px 24px;
                    font-weight: 600;
                    font-size: 11pt;
                }
                QPushButton:hover {
                    background-color: #357ABD;
                }
                QPushButton:pressed {
                    background-color: #2E6DA4;
                }
            """)
            
            self.status_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: #6B7280;
                    color: white;
                    border: none;
                    border-radius: 6px;
                    padding: 8px 16px;
                    font-weight: 600;
                }}
                QPushButton:hover {{
                    background-color: #4B5563;
                }}
                QPushButton:pressed {{
                    background-color: #374151;
                }}
            """)
            
            # Разделитель
            self.status_line.setStyleSheet(f"QFrame {{ color: {border_color}; max-height: 1px; }}")
            
            # Группа статуса
            self.status_box.setStyleSheet(f"""
                QGroupBox {{
                    font-weight: bold;
                    border: none;
                    margin-top: 8px;
                    color: {text_color};
                }}
            """)
            
        else:
            # Светлая тема
            bg_color = "#F0F2F5"
            card_color = "#FFFFFF"
            border_color = "#D1D5DB"
            text_color = "#1A1A1A"
            text_muted = "#6B7280"
            hover_bg = "#F3F4F6"
            selection_bg = "#E3F2FD"
            selection_text = "#1A1A1A"
            
            # Общий фон
            self.setStyleSheet(f"QMainWindow {{ background-color: {bg_color}; }}")
            
            # Заголовок
            self.header_label.setStyleSheet(f"color: {text_color}; margin-bottom: 4px;")
            self.subtitle_label.setStyleSheet(f"color: {text_muted};")
            
            # Кнопка переключения темы
            self.theme_btn.setText("🌙 Темная тема")
            self.theme_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: #6B7280;
                    color: white;
                    border: none;
                    border-radius: 6px;
                    padding: 8px 16px;
                    font-weight: 600;
                }}
                QPushButton:hover {{
                    background-color: #4B5563;
                }}
            """)
            
            # Группы
            group_style = f"""
                QGroupBox {{
                    font-weight: bold;
                    border: 2px solid {border_color};
                    border-radius: 8px;
                    margin-top: 12px;
                    background: {card_color};
                    padding-top: 12px;
                }}
                QGroupBox::title {{
                    subcontrol-origin: margin;
                    left: 12px;
                    padding: 0 6px;
                    color: {text_color};
                }}
            """
            self.table_group.setStyleSheet(group_style)
            self.form_group.setStyleSheet(group_style)
            
            # Таблица
            self.table.setStyleSheet(f"""
                QTableWidget {{
                    background: {card_color};
                    border: 1px solid #E5E7EB;
                    border-radius: 6px;
                    gridline-color: #E5E7EB;
                    selection-background-color: {selection_bg};
                    selection-color: {selection_text};
                    color: {text_color};
                    font-size: 10pt;
                }}
                QHeaderView::section {{
                    background: linear-gradient(to bottom, #4A5568, #2D3748);
                    color: white;
                    padding: 10px 8px;
                    border: none;
                    border-right: 1px solid #1A202C;
                    font-weight: 600;
                    font-size: 10pt;
                }}
                QHeaderView::section:first {{
                    border-top-left-radius: 6px;
                }}
                QHeaderView::section:last {{
                    border-top-right-radius: 6px;
                    border-right: none;
                }}
                QTableWidget::item {{
                    padding: 4px;
                    border: none;
                    color: {text_color};
                }}
                QTableWidget::item:selected {{
                    background-color: {selection_bg};
                    color: {selection_text};
                }}
                QTableWidget::item:hover:!selected {{
                    background-color: {hover_bg};
                }}
            """)
            
            # Поля ввода
            input_style = f"""
                QLineEdit {{
                    border: 2px solid {border_color};
                    border-radius: 6px;
                    padding: 8px 12px;
                    background: {card_color};
                    color: {text_color};
                    font-size: 10pt;
                    min-height: 20px;
                }}
                QLineEdit:focus {{
                    border: 2px solid #4A90E2;
                    background: #FAFBFC;
                }}
                QLineEdit:hover {{
                    border: 2px solid #9CA3AF;
                }}
            """
            for widget in [self.client_edit, self.cargo_edit, self.from_edit, 
                          self.to_edit, self.weight_edit, self.volume_edit]:
                widget.setStyleSheet(input_style)
            
            # Метки
            label_style = f"QLabel {{ color: #374151; font-weight: 500; min-width: 120px; }}"
            for label in [self.client_label, self.cargo_label, self.from_label,
                         self.to_label, self.weight_label, self.volume_label]:
                label.setStyleSheet(label_style)
            
            # Комбобоксы (города + статус)
            combo_style = f"""
                QComboBox {{
                    border: 2px solid {border_color};
                    border-radius: 6px;
                    padding: 8px 12px;
                    background: {card_color};
                    color: {text_color};
                    font-size: 10pt;
                    min-width: 150px;
                }}
                QComboBox:hover {{
                    border: 2px solid #9CA3AF;
                }}
                QComboBox:focus {{
                    border: 2px solid #4A90E2;
                }}
                QComboBox::drop-down {{
                    border: none;
                    width: 30px;
                }}
                QComboBox::down-arrow {{
                    image: none;
                    border-left: 5px solid transparent;
                    border-right: 5px solid transparent;
                    border-top: 6px solid {text_muted};
                    margin-right: 8px;
                }}
                QComboBox QAbstractItemView {{
                    background: {card_color};
                    color: {text_color};
                    border: 1px solid {border_color};
                    selection-background-color: {selection_bg};
                    selection-color: {selection_text};
                }}
            """
            for combo in [self.from_edit, self.to_edit, self.status_combo]:
                combo.setStyleSheet(combo_style)
            
            # Кнопки
            self.add_btn.setStyleSheet("""
                QPushButton {
                    background-color: #4A90E2;
                    color: white;
                    border: none;
                    border-radius: 8px;
                    padding: 12px 24px;
                    font-weight: 600;
                    font-size: 11pt;
                }
                QPushButton:hover {
                    background-color: #357ABD;
                }
                QPushButton:pressed {
                    background-color: #2E6DA4;
                }
            """)
            
            self.status_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: #6B7280;
                    color: white;
                    border: none;
                    border-radius: 6px;
                    padding: 8px 16px;
                    font-weight: 600;
                }}
                QPushButton:hover {{
                    background-color: #4B5563;
                }}
                QPushButton:pressed {{
                    background-color: #374151;
                }}
            """)
            
            # Разделитель
            self.status_line.setStyleSheet("QFrame { color: #E5E7EB; max-height: 1px; }")
            
            # Группа статуса
            self.status_box.setStyleSheet(f"""
                QGroupBox {{
                    font-weight: bold;
                    border: none;
                    margin-top: 8px;
                    color: {text_color};
                }}
            """)

    # ---------- Работа с данными ----------
    def _load_shipments(self) -> None:
        self.table.setRowCount(0)

        shipments = Shipment.query.order_by(Shipment.created_at.desc()).all()
        self.table.setRowCount(len(shipments))

        for row, sh in enumerate(shipments):
            self._set_row(row, sh)

        self.table.resizeRowsToContents()

    def _set_row(self, row: int, sh: Shipment) -> None:
        values = [
            str(sh.id),
            sh.client.name if sh.client else "",
            sh.cargo_description,
            sh.pickup_address,
            sh.delivery_address,
            STATUS_LABELS.get(sh.status, sh.status),
        ]
        for col, value in enumerate(values):
            item = QTableWidgetItem(value)
            if col == 0:
                item.setTextAlignment(Qt.AlignCenter)
            elif col == 5:
                item.setTextAlignment(Qt.AlignCenter)
                # Цвет статуса с учетом темы
                if self.is_dark_theme:
                    # Темная тема - светлые фоны с темным текстом
                    if sh.status == ShipmentStatus.NEW:
                        item.setForeground(QColor("#93C5FD"))  # Светло-синий
                        item.setBackground(QColor("#1E3A5F"))  # Темно-синий фон
                    elif sh.status == ShipmentStatus.IN_TRANSIT:
                        item.setForeground(QColor("#FCD34D"))  # Светло-желтый
                        item.setBackground(QColor("#78350F"))  # Темно-оранжевый фон
                    elif sh.status == ShipmentStatus.DELIVERED:
                        item.setForeground(QColor("#6EE7B7"))  # Светло-зеленый
                        item.setBackground(QColor("#064E3B"))  # Темно-зеленый фон
                    elif sh.status == ShipmentStatus.CANCELED:
                        item.setForeground(QColor("#FCA5A5"))  # Светло-красный
                        item.setBackground(QColor("#7F1D1D"))  # Темно-красный фон
                else:
                    # Светлая тема - темные тексты со светлыми фонами
                    if sh.status == ShipmentStatus.NEW:
                        item.setForeground(QColor("#1E40AF"))  # Темно-синий
                        item.setBackground(QColor("#DBEAFE"))  # Светло-синий фон
                    elif sh.status == ShipmentStatus.IN_TRANSIT:
                        item.setForeground(QColor("#92400E"))  # Темно-оранжевый
                        item.setBackground(QColor("#FEF3C7"))  # Светло-желтый фон
                    elif sh.status == ShipmentStatus.DELIVERED:
                        item.setForeground(QColor("#065F46"))  # Темно-зеленый
                        item.setBackground(QColor("#D1FAE5"))  # Светло-зеленый фон
                    elif sh.status == ShipmentStatus.CANCELED:
                        item.setForeground(QColor("#991B1B"))  # Темно-красный
                        item.setBackground(QColor("#FEE2E2"))  # Светло-красный фон
            self.table.setItem(row, col, item)

    def _current_shipment_id(self) -> Optional[int]:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if not item:
            return None
        try:
            return int(item.text())
        except ValueError:
            return None

    # ---------- Обработчики ----------
    def _on_row_selected(self) -> None:
        shipment_id = self._current_shipment_id()
        if shipment_id is None:
            return
        shipment = Shipment.query.get(shipment_id)
        if not shipment:
            return
        label = STATUS_LABELS.get(shipment.status, shipment.status)
        idx = self.status_combo.findText(label)
        if idx >= 0:
            self.status_combo.setCurrentIndex(idx)

        # Обновляем маршрут на карте по выбранной заявке
        self.map_widget.set_route(shipment.pickup_address or "", shipment.delivery_address or "")

    def _on_add_clicked(self) -> None:
        client_name = self.client_edit.text().strip()
        cargo = self.cargo_edit.text().strip()
        addr_from = self.from_edit.currentText().strip()
        addr_to = self.to_edit.currentText().strip()
        weight = self.weight_edit.text().strip()
        volume = self.volume_edit.text().strip()

        if not client_name or not cargo or not addr_from or not addr_to:
            QMessageBox.critical(self, "Ошибка", "Заполните все обязательные поля (*)")
            return

        try:
            client = get_or_create_client(client_name)
            shipment = Shipment(
                client_id=client.id,
                cargo_description=cargo,
                pickup_address=addr_from,
                delivery_address=addr_to,
                weight_kg=float(weight.replace(",", ".")) if weight else None,
                volume_m3=float(volume.replace(",", ".")) if volume else None,
            )
            db.session.add(shipment)
            db.session.commit()
        except Exception as exc:  # noqa: BLE001
            db.session.rollback()
            QMessageBox.critical(
                self,
                "Ошибка",
                f"Не удалось сохранить заявку:\n{exc}",
            )
            return

        # Очистка полей
        for w in [
            self.client_edit,
            self.cargo_edit,
            self.from_edit,
            self.to_edit,
            self.weight_edit,
            self.volume_edit,
        ]:
            w.clear()

        self._load_shipments()

    def _on_update_status_clicked(self) -> None:
        shipment_id = self._current_shipment_id()
        if shipment_id is None:
            QMessageBox.information(
                self,
                "Информация",
                "Сначала выберите заявку в таблице.",
            )
            return

        label = self.status_combo.currentText()
        new_status = LABEL_TO_STATUS.get(label)
        if not new_status:
            QMessageBox.critical(self, "Ошибка", "Некорректный статус.")
            return

        shipment = Shipment.query.get(shipment_id)
        if not shipment:
            QMessageBox.critical(self, "Ошибка", "Заявка не найдена.")
            return

        try:
            shipment.status = new_status
            db.session.commit()
        except Exception as exc:  # noqa: BLE001
            db.session.rollback()
            QMessageBox.critical(
                self,
                "Ошибка",
                f"Не удалось обновить статус:\n{exc}",
            )
            return

        self._load_shipments()


def main() -> None:
    # Убедимся, что таблицы созданы
    with flask_app.app_context():
        db.create_all()

    app = QApplication([])
    win = DostavkaWindow()
    win.show()
    app.exec()


if __name__ == "__main__":
    main()

