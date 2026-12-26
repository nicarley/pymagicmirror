"""Presentation-only styles shared by the native and browser editors."""

DESKTOP_PALETTE = {
    "light": {
        "canvas": "#f2f4f3", "surface": "#ffffff", "inset": "#f8faf9",
        "text": "#172d32", "secondary": "#53676b", "border": "#dce4e2",
        "control_border": "#8b9e9b", "hover": "#eaf0ee", "pressed": "#dae6e2",
        "accent": "#176c60", "accent_hover": "#10564c", "focus": "#168575",
        "selection": "#dceee8", "selection_text": "#125b50",
    },
    "dark": {
        "canvas": "#111c21", "surface": "#1b2a30", "inset": "#152329",
        "text": "#edf5f2", "secondary": "#acbdb9", "border": "#34474b",
        "control_border": "#738b89", "hover": "#283d42", "pressed": "#344e52",
        "accent": "#247969", "accent_hover": "#1b6659", "focus": "#82d7bc",
        "selection": "#24483f", "selection_text": "#b5ecd9",
    },
}

DESKTOP_QSS = """
QLabel#dialogTitle { font-size: 23pt; font-weight: 600; }
QLabel#contextHeader { padding-bottom: 12px; }
QListWidget#settingsNavigation {
    background: @canvas; border: none; padding: 6px 10px 6px 0;
}
QListWidget#settingsNavigation::item {
    min-height: 30px; padding: 9px 14px; margin: 3px 0;
    border: 1px solid transparent; border-radius: 9px; color: @secondary;
}
QListWidget#settingsNavigation::item:selected {
    background: @selection; color: @selection_text;
    border-color: @selection; font-weight: 600;
}
QListWidget#settingsNavigation::item:hover { background: @hover; }
QListWidget#settingsNavigation:focus::item:selected { border-color: @focus; }
QTabWidget::pane { border: none; top: 0; }
QGroupBox { border-radius: 12px; margin-top: 24px; padding: 22px 18px 18px; }
QGroupBox::title { subcontrol-origin: margin; left: 16px; top: 5px; padding: 0 4px; }
QPushButton { border-radius: 8px; padding: 9px 16px; }
QScrollBar:vertical { width: 9px; background: @canvas; margin: 0; }
QScrollBar::handle:vertical { background: @control_border; border-radius: 4px; min-height: 32px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
"""

WEB_CSS = r"""
:root{--bg:#eef2f0;--panel:#f6f8f7;--panel2:#fff;--panel3:#f8faf9;--line:#dce4e1;--control-line:#8b9e99;--text:#172d32;--muted:#53676b;--accent:#176c60;--accent-hi:#10564c;--accent-text:#125b50;--selection:#e2f0ea;--selection-line:#99c6b6;--button:#edf2ef;--button-hover:#dfe9e4;--focus:#168575;--shadow:none}
body{height:100vh;height:100dvh;font-family:"Segoe UI",system-ui,sans-serif;font-size:14px;letter-spacing:.01em}
header{min-height:80px;padding:16px 28px;gap:16px}
.brand{flex-direction:row;align-items:center;gap:12px}.brand-mark{width:38px;height:38px;border:1px solid #b3c8bf;border-radius:12px;display:grid;place-items:center;background:var(--selection);color:var(--accent-text)}
.brand-mark svg{width:23px;height:23px}.brand-copy{display:flex;flex-direction:column;gap:2px}.brand strong{font-size:17px;font-weight:650;letter-spacing:-.4px}.brand span{font-size:11px}.brand .brand-kicker{letter-spacing:.12em;text-transform:uppercase;font-size:9px;font-weight:650}
.header-actions{gap:8px}.header-actions button{font-size:12px;padding:9px 13px}.header-actions #start-stream-btn{background:var(--selection);color:var(--accent-text)}
#container{display:grid;grid-template-columns:98px minmax(300px,1fr) 410px;min-height:0}
.tabs{flex-direction:column;gap:8px;overflow:visible;border-bottom:0;border-right:1px solid var(--line);padding:24px 10px;background:var(--panel2)}
.tab-btn{flex:0 0 auto;display:flex;flex-direction:column;align-items:center;gap:8px;min-height:72px;width:100%;padding:12px 3px;border:0;border-radius:10px;font-size:12px;white-space:normal;font-weight:550}
.tab-btn svg{width:21px;height:21px;stroke-width:1.6}.tab-btn.active{background:var(--selection);color:var(--accent-text)}
#preview-workspace{min-width:0;min-height:0;display:flex;flex-direction:column;padding:28px 32px 22px;gap:22px;background:var(--bg)}
.workspace-heading{display:flex;justify-content:space-between;align-items:center;gap:18px}.eyebrow{font-size:10px;text-transform:uppercase;letter-spacing:.14em;font-weight:650;color:var(--muted);margin:0 0 6px}.workspace-heading h1{font-size:24px;line-height:1.25;letter-spacing:-.7px;margin:0;font-weight:600}.workspace-heading p{margin:7px 0 0;color:var(--muted);font-size:12px}
.page-control{width:150px;flex-shrink:0}.page-control label{font-size:10px;margin-bottom:5px}.page-control select{min-height:36px;font-size:12px;padding:7px 10px;background:var(--panel2)}
.display-stage{min-height:0;flex:1;display:flex;align-items:center;justify-content:center;padding:10px 0}
#preview-pane{width:100%;height:auto;min-height:0;aspect-ratio:16/9;max-height:100%;border:6px solid #1c2d33;border-radius:13px;box-shadow:0 22px 45px -22px #183b3c66,0 3px 6px #152c331a;background:#080f14}
#preview-img{position:absolute;inset:0}.preview-note{display:none}.preview-error{font-size:13px;background:#101d25;color:#d3e2df}
.preview-toolbar{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap}.mode-switch{display:flex;border:1px solid var(--line);background:var(--panel2);border-radius:9px;padding:4px;gap:3px}.mode-switch button{background:transparent;color:var(--muted);min-height:34px;padding:7px 15px;font-size:12px;border-radius:6px}.mode-switch button[aria-pressed=true]{background:var(--selection);color:var(--accent-text)}
#workspace-hint{color:var(--muted);font-size:11px;max-width:38ch;text-align:right;line-height:1.5;margin:0}.preview-caption{display:flex;justify-content:space-between;border-top:1px solid var(--line);padding-top:15px;gap:14px;color:var(--muted);font-size:10px;letter-spacing:.03em}
#overlay[hidden]{display:none!important}.widget-box{border:1px solid #87d6bd;background:#0d403719;color:transparent;align-items:flex-start;justify-content:flex-start;padding:5px;border-radius:4px}.widget-box:hover,.widget-box.active{border:2px solid #9be6cd;background:#0d403752;color:#fff;text-shadow:0 1px 4px #000}.widget-box.locked{background:#604a131c;color:transparent}.widget-box.locked:hover{color:#fff}.resize-handle{background:#176c60;border:1px solid #9be6cd;border-radius:4px}
#settings-pane{min-height:0;border-left:1px solid var(--line);background:var(--panel)}#settings-content{overflow:auto;padding:28px 22px;scrollbar-width:thin}.tab-intro{margin:0 0 24px}.tab-intro h1{font-size:22px;letter-spacing:-.5px;margin-bottom:8px;font-weight:600}.tab-intro p{font-size:12px;line-height:1.6}
.section{border-radius:12px;margin-bottom:16px;padding:18px;box-shadow:none}.section h2{font-size:14px;margin-bottom:17px;font-weight:650}.section h3{font-size:12px}.grid-2{grid-template-columns:1fr;gap:15px}label{font-size:12px;margin-bottom:7px;color:var(--muted)}input[type=text],input[type=password],input[type=number],select,textarea{min-height:40px;font-size:13px;border-radius:7px;padding:8px 10px;background:var(--panel2)}button{min-height:40px;font-size:13px;border-radius:7px}.form-group{margin-bottom:15px}.helper-text,.muted{font-size:12px}.inline-row{gap:8px}
.widget-editor{display:flex;flex-direction:column;gap:20px;min-height:0}.widget-list{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px;border-right:0;border-bottom:1px solid var(--line);padding:0 0 16px;max-height:220px;overflow:auto}.widget-nav-item{padding:10px;gap:4px;border:1px solid var(--line);background:var(--panel3)!important}.widget-nav-item strong{font-size:12px}.widget-nav-item span{font-size:10px}.widget-nav-item.selected{background:var(--selection)!important;border-color:var(--selection-line)}.widget-title{font-size:16px}.widget-header{gap:10px}.widget-header .compact{margin:0}.widget-actions{width:100%;border-top:1px solid var(--line);padding-top:7px}.widget-actions summary{cursor:pointer;color:var(--muted);font-size:11px;min-height:34px;padding:8px 0}.widget-actions .inline-row{margin-top:8px}
.disclosure{padding:0}.disclosure>summary{padding:17px 18px;cursor:pointer;font-size:13px;font-weight:600}.disclosure>.section-body{padding:0 18px 18px}.layout-details{margin-top:18px}.layout-details summary{font-size:12px}.section-body>.inline-row:first-child{margin-top:0}.league-fields{grid-template-columns:1fr}
#settings-footer{position:static;padding:17px 22px;gap:10px}#settings-footer button{font-size:12px;padding:10px 15px}#dirty-indicator{font-size:11px}#status{font-size:11px;line-height:1.5}
#container.streaming{grid-template-columns:1fr}#container.streaming>.tabs{display:none}#container.streaming #preview-workspace{max-width:1500px;width:100%;margin:auto;flex:1}#container.streaming .mode-switch{display:none}
@media(min-width:1700px){#container{grid-template-columns:110px minmax(0,1fr) 450px}#preview-workspace{padding:36px 48px 28px}#settings-content{padding:32px 26px}}
@media(max-width:1150px){#container{grid-template-columns:82px minmax(260px,1fr) 350px}#preview-workspace{padding:24px 20px 20px}.workspace-heading{align-items:flex-start;flex-direction:column;gap:14px}.page-control{width:100%}.page-control label{display:none}#settings-content{padding:24px 16px}#workspace-hint{max-width:100%;text-align:left}}
@media(max-width:900px){body{height:auto;min-height:100dvh}header{padding:16px 22px}#container{display:grid;grid-template-columns:76px minmax(0,1fr);flex:1}.tabs{grid-row:1/3;position:sticky;top:0;align-self:start;min-height:calc(100dvh - 80px);padding:18px 6px}#preview-workspace{padding:24px;min-height:380px;gap:18px}.workspace-heading{flex-direction:row;align-items:center}.page-control{width:145px}.display-stage{min-height:200px}#preview-pane{height:auto;min-height:0;max-height:none}#settings-pane{grid-column:2;border-top:1px solid var(--line);border-left:0;min-height:0}#settings-content{padding:26px;overflow:visible}.grid-2{grid-template-columns:repeat(2,minmax(0,1fr))}#settings-footer{position:sticky;bottom:0;z-index:4}#container.streaming{grid-template-columns:1fr}#container.streaming #preview-pane{height:auto;flex:0 1 auto}.preview-toolbar{flex-wrap:nowrap}#workspace-hint{text-align:right;max-width:32ch}}
@media(max-width:600px){header{padding:15px 16px;flex-direction:column;align-items:stretch;gap:14px;min-height:0}.header-actions{width:100%;gap:6px}.header-actions>button{min-height:44px;flex:1;font-size:11px;padding:8px}.brand-mark{width:34px;height:34px}.brand strong{font-size:16px}#container{display:flex;flex-direction:column}.tabs{flex-direction:row;position:static;min-height:0;overflow-x:auto;padding:8px;gap:4px;border-right:0;border-bottom:1px solid var(--line)}.tab-btn{flex:1 0 58px;min-height:62px;padding:8px 4px;gap:5px;font-size:10px}.tab-btn svg{width:19px;height:19px}#preview-workspace{padding:22px 16px;min-height:0;gap:18px}.workspace-heading h1{font-size:21px}.workspace-heading p{font-size:11px}.page-control{width:120px}.display-stage{min-height:0;padding:0}#preview-pane{min-height:0;border-width:4px;border-radius:9px}.preview-toolbar{flex-wrap:wrap;gap:10px}.mode-switch{width:100%}.mode-switch button{flex:1;min-height:40px}#workspace-hint{text-align:left;max-width:none}.preview-caption{font-size:9px}#settings-content{padding:24px 16px}.grid-2{grid-template-columns:1fr}input[type=text],input[type=password],input[type=number],select,textarea{font-size:16px;min-height:44px}button{min-height:44px}#settings-footer{padding:14px 16px;padding-bottom:max(14px,env(safe-area-inset-bottom))}.widget-nav-item strong{font-size:12px}.widget-nav-item span{font-size:11px}.section{padding:18px}.section.disclosure{padding:0}}
@media(prefers-color-scheme:dark){:root{--bg:#111c21;--panel:#152329;--panel2:#1b2a30;--panel3:#19272c;--line:#34474b;--control-line:#738b89;--text:#edf5f2;--muted:#acbdb9;--accent:#247969;--accent-hi:#1b6659;--accent-text:#b5ecd9;--selection:#24483f;--selection-line:#568976;--button:#283d42;--button-hover:#344e52;--focus:#82d7bc}.brand-mark{border-color:#45675b}#preview-pane{border-color:#34474b;box-shadow:0 18px 50px -16px #0009}}
@media(prefers-contrast:more){:root{--line:var(--control-line);--muted:var(--text)}.widget-box{border-width:2px}}
"""
