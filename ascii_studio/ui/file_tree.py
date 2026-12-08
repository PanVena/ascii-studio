"""AsciiFileTree — дерево ASCII-файлів із пошуком, згортанням і перетягуванням між теками."""
import os
import shutil

from PySide6.QtCore import Qt, Signal, QMimeData, QPoint
from PySide6.QtGui import QColor, QDrag, QPixmap, QPainter, QPen
from PySide6.QtWidgets import QApplication, QMessageBox, QToolButton, QTreeWidget, QTreeWidgetItem

from ..core.files import ART_EXT, sidecar_path
from ..i18n import tr
from ..theme import THEME


ASCII_FILE_TREE_ROLE = Qt.UserRole
DRAG_MIME = "application/x-ascii-studio-paths"


class AsciiFileTree(QTreeWidget):
    """Дерево ASCII-файлів: теки згорнуті типово, розгортання/згортання — стрілкою-гілкою або подвійним кліком."""

    moved = Signal(object)  # після переміщення файлів/тек; власник оновлює лічильник і фільтр

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setRootIsDecorated(True)
        self._nodes = {}
        self._base_folder = None
        self._drag_origin = None
        self._drop_target = None
        self._dragging = False

    def populate(self, names):
        """Будує дерево зі списку відносних шляхів; теки зверху, файли знизу, типово все згорнуто."""
        self.clear()
        self._nodes = {}
        for name in sorted(names):
            parts = name.split("/")
            parent_item = None
            for i, part in enumerate(parts):
                is_dir = i < len(parts) - 1
                path = "/".join(parts[:i + 1])
                node_key = path + "/" if is_dir else path
                item = self._nodes.get(node_key)
                if item is None:
                    label = f"📁 {part}" if is_dir else part
                    item = QTreeWidgetItem([label])
                    item.setData(0, ASCII_FILE_TREE_ROLE, path)
                    self._nodes[node_key] = item
                    if parent_item is None:
                        self.addTopLevelItem(item)
                    else:
                        parent_item.addChild(item)
                parent_item = item
        # Все залишаємо згорнутим — список малюнків має бути компакним.
        self._sort_children(self.invisibleRootItem())

    def _sort_children(self, item):
        """Сортує дітей вузла: теки зверху, решта знизу; у середині — за алфавітом."""
        children = [item.child(i) for i in range(item.childCount())]
        dirs = sorted([c for c in children if c.childCount() > 0], key=lambda c: c.text(0))
        files = sorted([c for c in children if c.childCount() == 0], key=lambda c: c.text(0))
        ordered = dirs + files
        while item.childCount():
            item.takeChild(0)
        for c in ordered:
            item.addChild(c)
            if c.childCount():
                self._sort_children(c)

    def full_name(self, item):
        """Повний відносний шлях вузла."""
        return item.data(0, ASCII_FILE_TREE_ROLE) or item.text(0)

    def apply_filter(self, q, expanded=None):
        """Сховує невідповідні вузли; при пошуку розгортає предків збігів."""
        q = q.strip().lower()
        root = self.invisibleRootItem()
        for i in range(root.childCount()):
            self._filter_node(root.child(i), q)
        if expanded is not None:
            for key, item in self._nodes.items():
                if key.endswith("/"):
                    item.setExpanded(key in expanded)
        elif not q:
            for i in range(root.childCount()):
                self._collapse_all(root.child(i))

    def _collapse_all(self, item):
        """Рекурсивно згортає вузол і всіх його нащадків."""
        item.setExpanded(False)
        for i in range(item.childCount()):
            self._collapse_all(item.child(i))

    def toggle_all(self) -> None:
        """Перемикає розгортання всіх теок верхнього рівня."""
        root = self.invisibleRootItem()
        top = [root.child(i) for i in range(root.childCount())]
        if any(t.isExpanded() for t in top):
            for t in top:
                self._collapse_all(t)
        else:
            self.expandAll()

    def _filter_node(self, item, q):
        visible = (q in item.data(0, ASCII_FILE_TREE_ROLE).lower()) if q else True
        for i in range(item.childCount()):
            if self._filter_node(item.child(i), q):
                visible = True
                break
        item.setHidden(not visible)
        if visible and q:
            item.setExpanded(True)
        return visible

    def first_visible_item(self):
        """Перший насправді видимий лист (файл) у DFS-порядку (усі предки розгорнуті)."""
        root = self.invisibleRootItem()
        for i in range(root.childCount()):
            found = self._first_visible_leaf(root.child(i))
            if found is not None:
                return found
        return None

    def _first_visible_leaf(self, item):
        if item.isHidden() or not self._ancestors_expanded(item):
            return None
        if item.childCount() == 0:
            return item
        if not item.isExpanded():
            return None
        for i in range(item.childCount()):
            found = self._first_visible_leaf(item.child(i))
            if found is not None:
                return found
        return None

    def _ancestors_expanded(self, item):
        root = self.invisibleRootItem()
        parent = item.parent()
        while parent is not None and parent is not root:
            if not parent.isExpanded():
                return False
            parent = parent.parent()
        return True

    # --- перетягування: переміщення файлів/тек між теками ---

    def set_base_folder(self, folder: str) -> None:
        """Увімкнути перетягування: переміщення виділеного у/з теки цієї базової теки."""
        self._base_folder = folder
        self.setAcceptDrops(True)
        self.setToolTip(tr("tt_tree_move"))

    def mousePressEvent(self, event):
        self._drag_origin = event.position().toPoint() if event.button() == Qt.LeftButton else None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (self._base_folder is not None and self._drag_origin is not None and not self._dragging
                and event.buttons() & Qt.LeftButton and self.selectedItems()
                and (event.position().toPoint() - self._drag_origin).manhattanLength()
                        >= QApplication.startDragDistance()):
            self._drag_origin = None
            self._start_move_drag()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_origin = None
        super().mouseReleaseEvent(event)

    def _start_move_drag(self):
        if self._dragging:
            return
        paths = [self.full_name(i) + ("" if i.childCount() else ART_EXT) for i in self.selectedItems()]
        if not paths:
            return
        self._dragging = True
        try:
            mime = QMimeData()
            mime.setData(DRAG_MIME, "\n".join(paths).encode("utf-8"))
            drag = QDrag(self)
            drag.setMimeData(mime)
            pm = self._drag_pixmap([os.path.basename(p) for p in paths])
            drag.setPixmap(pm)
            drag.setHotSpot(QPoint(pm.width() // 2, pm.height() // 2))
            drag.exec(Qt.MoveAction)
        finally:
            self._highlight(None)
            self._dragging = False

    def _drag_pixmap(self, names):
        """Рендерує підпис виділеного як образ перетягування — візуальний зворотний зв'язок."""
        label = " + ".join(names)
        if len(label) > 48:
            label = label[:45] + "..."
        metrics = self.fontMetrics()
        text_w = metrics.horizontalAdvance(label)
        text_h = metrics.height()
        pad = 10
        w = max(text_w + 2 * pad, 48)
        h = text_h + 2 * pad
        pm = QPixmap(w, h)
        pm.fill(QColor(THEME["bg_widget"]))
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(THEME["accent"]), 2))
        painter.drawRect(1, 1, w - 2, h - 2)
        painter.setPen(QColor(THEME["text"]))
        painter.drawText(pm.rect().adjusted(pad, 0, -pad, 0), Qt.AlignCenter, label)
        painter.end()
        return pm

    def dragEnterEvent(self, event):
        if self._base_folder is not None and event.source() is self and event.mimeData().hasFormat(DRAG_MIME):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self._base_folder is not None and event.source() is self and event.mimeData().hasFormat(DRAG_MIME):
            self._highlight(self._target_folder(self.itemAt(event.position().toPoint())))
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._highlight(None)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._highlight(None)
        if self._base_folder is None or event.source() is not self or not event.mimeData().hasFormat(DRAG_MIME):
            event.ignore()
            return
        sources = [s for s in bytes(event.mimeData().data(DRAG_MIME)).decode("utf-8").split("\n") if s]
        self._move(sources, self._target_folder(self.itemAt(event.position().toPoint())))
        event.acceptProposedAction()

    def _target_folder(self, item):
        """Відносний шлях теки, у яку впастило: сама тека, її батько (для файла) або корінь."""
        if item is None:
            return ""
        if item.childCount():
            return self.full_name(item)
        parent = item.parent()
        return self.full_name(parent) if parent is not None else ""

    def _move(self, sources, target):
        base = self._base_folder
        target_dir = os.path.join(base, target) if target else base
        try:
            os.makedirs(target_dir, exist_ok=True)
        except OSError as exc:
            self._move_error(str(exc))
            return
        errors = []
        expanded = {key for key, item in self._nodes.items() if key.endswith("/") and item.isExpanded()}
        for src in sources:
            src_path = os.path.join(base, src)
            if not os.path.exists(src_path):
                continue
            dst = os.path.join(target_dir, os.path.basename(src))
            if os.path.abspath(src_path) == os.path.abspath(dst):
                continue
            if os.path.isdir(src_path) and target and (target == src or target.startswith(src + "/")):
                errors.append(tr("msg_move_into_self", name=os.path.basename(src)))
                continue
            is_art = not os.path.isdir(src_path) and src.endswith(ART_EXT)
            if os.path.lexists(dst) or (is_art and os.path.lexists(sidecar_path(dst))):
                errors.append(tr("msg_move_exists", name=os.path.basename(src)))
                continue
            try:
                shutil.move(src_path, dst)
                if is_art and os.path.exists(sidecar_path(src_path)):
                    try:
                        shutil.move(sidecar_path(src_path), sidecar_path(dst))
                    except (OSError, shutil.Error):
                        shutil.move(dst, src_path)
                        raise
                if not is_art:
                    prefix = src + "/"
                    new_prefix = os.path.relpath(dst, base).replace(os.sep, "/") + "/"
                    expanded = {new_prefix + key[len(prefix):] if key.startswith(prefix) else key
                                for key in expanded}
            except (OSError, shutil.Error) as exc:
                errors.append(f"{os.path.basename(src)}: {exc}")
        self.moved.emit(expanded)
        if errors:
            self._move_error("\n".join(errors))

    def _move_error(self, message):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle(tr("msg_move_error_title"))
        box.setText(message)
        box.exec()

    def _highlight(self, folder):
        if folder != self._drop_target:
            self._drop_target = folder
            self.viewport().update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._drop_target is None:
            return
        rect = self.viewport().rect()
        if self._drop_target:
            item = self._nodes.get(self._drop_target + "/")
            if item is None:
                return
            row = self.visualItemRect(item)
            rect.setTop(row.top())
            rect.setBottom(row.bottom())
        painter = QPainter(self.viewport())
        painter.setPen(QPen(QColor(THEME["accent"]), 2))
        painter.drawRect(rect.adjusted(1, 1, -1, -1))
        painter.end()


class TreeToggleButton(QToolButton):
    """Кнопка-перемикач «розгорнути/згорнути все» для дерева; іконка відображає поточний стан."""

    def __init__(self, tree: AsciiFileTree, parent=None):
        super().__init__(parent)
        self._tree = tree
        self.setToolTip(tr("tt_toggle_tree"))
        self.setAccessibleName(tr("tt_toggle_tree"))
        self.clicked.connect(self._toggle)
        tree.itemExpanded.connect(lambda *_: self._sync())
        tree.itemCollapsed.connect(lambda *_: self._sync())
        self._sync()

    def _toggle(self):
        self._tree.toggle_all()
        self._sync()

    def _sync(self):
        root = self._tree.invisibleRootItem()
        any_expanded = any(root.child(i).isExpanded() for i in range(root.childCount()))
        self.setText("▼" if any_expanded else "▶")


class _DragSelectTree(AsciiFileTree):
    """Дерево: клік — один, Ctrl+клік — кілька, клік по вибраному (без Ctrl) — drag у кадри."""

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            item = self.itemAt(event.pos())
            is_ctrl = bool(event.modifiers() & Qt.ControlModifier)
            # Drag тільки коли клік по ВЖЕ вибраному без Ctrl
            self.setDragEnabled(bool(item and item.isSelected() and not is_ctrl))
        super().mousePressEvent(event)
