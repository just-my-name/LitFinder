"""Application-wide font zoom via Ctrl+Wheel (fast per-widget font roles)."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QFont
from PySide6.QtWidgets import QApplication, QDialog, QToolTip, QWidget

from ..theme import font_roles

MIN_SCALE = 0.8
MAX_SCALE = 1.4
STEP = 0.1
# Coalesce a rapid Ctrl+wheel series into one font/layout pass.  At 70 ms a
# busy event loop could fire between wheel notches, repeating the expensive
# expanded-card reflow for every notch.  150 ms still feels immediate and
# collapses a normal wheel/touchpad gesture into a single reflow.
WHEEL_SETTLE_MS = 150


class FontZoomController(QObject):
    """One global font scale for all windows, without restyling the app.

    Font sizes are no longer declared in QSS.  Each widget whose objectName
    has a role in ``theme.font_roles()`` gets a QFont pixel size scaled from
    its role.  Zooming therefore only changes ~370 QFonts instead of making Qt
    re-parse/re-polish the full stylesheet for all ~1000 widgets (which took
    over 2 seconds per step with 20 expanded result cards).
    """

    scaleChanged = Signal(float)

    def __init__(self, app: QApplication):
        super().__init__(app)
        self.app = app
        self._base_font = QFont(app.font())
        self._roles = font_roles()
        self._scale = 1.0
        self._pending_scale = 1.0
        self._applying = False
        self._wheel_timer = QTimer(self)
        self._wheel_timer.setSingleShot(True)
        self._wheel_timer.setInterval(WHEEL_SETTLE_MS)
        self._wheel_timer.timeout.connect(self._flush_wheel)
        app.setProperty("litfinder_font_scale", 1.0)
        app.installEventFilter(self)
        for widget in app.allWidgets():
            self._apply_widget_role(widget)

    @property
    def scale(self) -> float:
        return self._scale

    def _font_for_scale(self) -> QFont:
        f = QFont(self._base_font)
        f.setPointSizeF(self._base_font.pointSizeF() * self._scale)
        return f

    # ------------------------------------------------------------------ fonts
    def _apply_widget_role(self, widget: QWidget) -> bool:
        base = self._roles.get(widget.objectName())
        if base is None:
            return False
        try:
            px = max(8, int(base * self._scale + 0.5))
            if widget.font().pixelSize() == px:
                return False
            f = QFont(widget.font())
            f.setPixelSize(px)
            widget.setFont(f)
            return True
        except (RuntimeError, TypeError):
            return False

    def _apply_all_roles(self) -> None:
        if self._applying:
            return
        self._applying = True
        try:
            for widget in self.app.allWidgets():
                self._apply_widget_role(widget)
        finally:
            self._applying = False

    def refresh_fonts(self) -> None:
        """Restore current-scale role fonts after an app-wide stylesheet swap."""
        self._apply_all_roles()
        QTimer.singleShot(0, self._fit_visible_dialogs)

    # ------------------------------------------------------------------ zoom
    def set_scale(self, scale: float, announce: bool = True) -> None:
        scale = round(max(MIN_SCALE, min(MAX_SCALE, float(scale))), 2)
        self._wheel_timer.stop()
        self._pending_scale = scale
        if abs(scale - self._scale) < 0.0001:
            return
        self._scale = scale
        # Only the default font + role-fonted widgets are touched.  The QSS is
        # static now, so no full setStyleSheet()/re-polish is needed.
        self.app.setFont(self._font_for_scale())
        self._apply_all_roles()
        self.app.setProperty("litfinder_font_scale", scale)
        self.scaleChanged.emit(scale)
        # Width-fixed dialogs need an explicit hfw resize after fonts grow.
        QTimer.singleShot(0, self._fit_visible_dialogs)
        if announce:
            try:
                QToolTip.showText(QCursor.pos(), f"字体大小 {int(round(scale * 100))}%")
            except Exception:
                pass

    def reset(self) -> None:
        self.set_scale(1.0)

    def _queue_wheel(self, direction: int) -> None:
        self._pending_scale = round(
            max(MIN_SCALE, min(MAX_SCALE, self._pending_scale + direction * STEP)), 2
        )
        self._wheel_timer.start(WHEEL_SETTLE_MS)

    def _flush_wheel(self) -> None:
        if abs(self._pending_scale - self._scale) > 0.0001:
            self.set_scale(self._pending_scale)

    # ------------------------------------------------------------------ dialog fit
    @staticmethod
    def _fit_dialog(dialog: QDialog) -> None:
        """Grow a dialog to the height its wrapped contents need at its current width."""
        try:
            if dialog is None or not dialog.isVisible():
                return
            layout = dialog.layout()
            if layout is None:
                return
            layout.activate()
            need = dialog.height()
            if layout.hasHeightForWidth():
                need = max(need, int(layout.heightForWidth(dialog.width())))
            need = max(need, dialog.minimumSizeHint().height())
            if need > dialog.height():
                dialog.resize(dialog.width(), need)
        except (RuntimeError, TypeError, ValueError):
            pass

    def _fit_visible_dialogs(self) -> None:
        for widget in self.app.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                self._fit_dialog(widget)

    # ------------------------------------------------------------------ events
    def eventFilter(self, watched, event):  # noqa: N802
        et = event.type()
        if et == QEvent.Type.Polish and isinstance(watched, QWidget):
            # New widgets (cards from a new search, dialogs, find bars ...) get
            # their role font automatically as soon as Qt polishes them.
            if not self._applying:
                self._apply_widget_role(watched)
        elif et == QEvent.Type.Show and isinstance(watched, QDialog):
            QTimer.singleShot(0, lambda d=watched: self._fit_dialog(d))
        if et == QEvent.Type.Wheel and (
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ):
            delta = event.angleDelta().y()
            if delta == 0:
                delta = event.pixelDelta().y()
            if delta:
                self._queue_wheel(1 if delta > 0 else -1)
                event.accept()
                return True
        # Extra convenience: Ctrl+0 restores 100%, Ctrl+= / Ctrl+- adjust too.
        elif et == QEvent.Type.KeyPress and (
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ):
            key = event.key()
            if key == Qt.Key.Key_0:
                self.reset()
                event.accept()
                return True
            if key in (Qt.Key.Key_Equal, Qt.Key.Key_Plus):
                self.set_scale(self._scale + STEP)
                event.accept()
                return True
            if key == Qt.Key.Key_Minus:
                self.set_scale(self._scale - STEP)
                event.accept()
                return True
        return super().eventFilter(watched, event)


def install_font_zoom(app: QApplication) -> FontZoomController:
    existing = getattr(app, "_litfinder_font_zoom", None)
    if existing is not None:
        return existing
    controller = FontZoomController(app)
    app._litfinder_font_zoom = controller
    return controller
