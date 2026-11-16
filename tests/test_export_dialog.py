from PIL import Image

from framefix.imaging.loader import load_image
from framefix.ui.export_dialog import ExportDialog


def test_extension_must_match_selected_format(qtbot, tmp_path):
    source = tmp_path / "source.png"
    Image.new("RGB", (10, 10)).save(source)
    dialog = ExportDialog(load_image(source), None)
    qtbot.addWidget(dialog)
    dialog.path.setText(str(tmp_path / "unexpected.jpg"))
    dialog._accept()
    assert dialog.result() == 0
    assert dialog.error_label.text()
