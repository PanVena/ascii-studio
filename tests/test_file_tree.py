from unittest.mock import Mock


def test_drag_art_with_layers_into_folder_and_back(app, tmp_path, monkeypatch):
    from PySide6.QtCore import QPoint, Qt
    from ascii_studio.core.files import list_arts
    from ascii_studio.ui import file_tree

    folder = tmp_path / "folder"
    folder.mkdir()
    (folder / "other.txt").write_text("other")
    (tmp_path / "drawing.txt").write_text("art")
    (tmp_path / "drawing.layers.json").write_text("layers")
    tree = file_tree.AsciiFileTree()
    tree.set_base_folder(str(tmp_path))
    drag = Mock()
    monkeypatch.setattr(file_tree, "QDrag", lambda source: drag)
    for source, target in [("drawing", folder), ("folder/drawing", tmp_path)]:
        tree.populate(list_arts(str(tmp_path)))
        tree.expandAll()
        tree.setCurrentItem(tree._nodes[source])
        tree._start_move_drag()
        drag.exec.assert_called_with(Qt.MoveAction)
        event = Mock()
        event.source.return_value = tree
        event.mimeData.return_value = drag.setMimeData.call_args.args[0]
        pos = tree.visualItemRect(tree._nodes["folder/other"]).center() if target == folder else QPoint(-1, -1)
        event.position.return_value.toPoint.return_value = pos
        tree.dragMoveEvent(event)
        assert tree._drop_target == ("folder" if target == folder else "")
        event.acceptProposedAction.reset_mock()
        tree.dropEvent(event)
        assert tree._drop_target is None
        event.acceptProposedAction.assert_called_once()
        assert (target / "drawing.txt").read_text() == "art"
        assert (target / "drawing.layers.json").read_text() == "layers"


def test_picker_keeps_expanded_folders_after_move(app, tmp_path, monkeypatch):
    from ascii_studio.ui.dialogs.files import ArtPickerDialog

    for folder in ("source/nested", "target", "closed"):
        path = tmp_path / folder
        path.mkdir(parents=True)
        (path / "art.txt").write_text("art")
    monkeypatch.setattr(ArtPickerDialog, "folder", lambda self: str(tmp_path))
    picker = ArtPickerDialog()
    tree = picker.tree
    for key in ("source/", "source/nested/", "target/"):
        tree._nodes[key].setExpanded(True)
    tree._move(["source"], "target")
    for key in ("target/", "target/source/", "target/source/nested/"):
        assert tree._nodes[key].isExpanded()
    assert not tree._nodes["closed/"].isExpanded()
