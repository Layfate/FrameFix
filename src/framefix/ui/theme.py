"""Small native-widget theme; no downloaded fonts or assets."""

STYLE = """
QWidget { color: #e6e9ef; font-family: 'Segoe UI'; font-size: 10pt; }
QMainWindow, QDialog { background: #171a21; }
QToolBar { background: #1d212b; border: 0; spacing: 8px; padding: 12px; }
QToolBar QLabel#brand { color: #f5f7ff; font-size: 18pt; font-weight: 700; padding: 0 24px 0 4px; }
QPushButton, QToolButton { background: #2b3240; border: 1px solid #3a4354;
    border-radius: 6px; padding: 7px 12px; }
QPushButton:hover, QToolButton:hover { background: #364256; border-color: #718bb0; }
QPushButton:checked { background: #304862; border-color: #8ac4ff; }
QPushButton:disabled, QToolButton:disabled { color: #737e90; background: #232935; }
QPushButton#primary { background: #a7dbc9; color: #14291f; border: 0; font-weight: 600; }
QPushButton#primary:hover { background: #c0eddf; }
QPushButton#primary:disabled { background: #3b554c; color: #92a39c; }
QGroupBox { border: 1px solid #343c4b; border-radius: 8px; margin-top: 15px;
    padding: 18px 12px 12px; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 4px; color: #a9bbd0;
    font-weight: 600; }
QComboBox, QDoubleSpinBox, QSpinBox, QLineEdit { background: #222833; border: 1px solid #424d60;
    border-radius: 5px; padding: 6px; min-height: 20px; selection-background-color: #456584; }
QComboBox QAbstractItemView { background: #222833; selection-background-color: #456584; }
QSlider::groove:horizontal { background: #354052; height: 5px; border-radius: 2px; }
QSlider::handle:horizontal { background: #a7dbc9; width: 13px; margin: -4px 0; border-radius: 6px; }
QLabel#muted { color: #a0adc0; font-size: 9pt; }
QLabel#notice { background: #293444; padding: 10px; border-radius: 6px; }
QStatusBar { background: #1d212b; color: #adbbce; }
QScrollArea { background: #1b1f28; border: 0; }
QScrollArea > QWidget > QWidget { background: #1b1f28; }
QProgressBar { border: 0; background: #30394a; border-radius: 3px; max-height: 6px; }
QProgressBar::chunk { background: #a7dbc9; border-radius: 3px; }
QWidget:focus { outline: none; }
QPushButton:focus, QToolButton:focus, QComboBox:focus, QDoubleSpinBox:focus,
QSpinBox:focus, QLineEdit:focus { border: 2px solid #a4ccff; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 15px; height: 15px; }
QToolTip { background: #2b3545; color: #f0f4fa; border: 1px solid #7d95b6; }
"""
