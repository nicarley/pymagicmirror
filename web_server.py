import json
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlparse

from PySide6.QtGui import QFontDatabase

import pytz
from app_version import APP_VERSION, RELEASE_NOTES
from interface_theme import WEB_CSS
from remote_audio import RECEIVERS
from widget_layout import WIDGET_GAP
from weather_radar import RADAR_SOURCES
from widget_manager import WIDGET_CLASSES, preview_calendar


THEME_PRESETS = {
    "Liquid Glass": {"liquid_glass": True, "background_color": [0, 0, 0], "text_color": [224, 239, 255], "text_shadow_color": [0, 4, 12], "background_opacity": 0.35, "text_scale_multiplier": 1.0, "hide_widget_outlines": False, "font_family": "Segoe UI"},
    "Default": {"background_color": [0, 0, 0], "text_color": [255, 255, 255], "text_shadow_color": [0, 0, 0], "background_opacity": 0.0, "text_scale_multiplier": 1.0},
    "Mirror Pro": {"background_color": [10, 12, 15], "text_color": [236, 242, 248], "text_shadow_color": [4, 6, 10], "background_opacity": 0.45, "text_scale_multiplier": 1.0},
    "Black Background": {"background_color": [0, 0, 0], "text_color": [240, 240, 240], "text_shadow_color": [0, 0, 0], "background_opacity": 0.35, "text_scale_multiplier": 1.0},
    "High Contrast": {"background_color": [0, 0, 0], "text_color": [255, 255, 0], "text_shadow_color": [0, 0, 0], "background_opacity": 0.25, "text_scale_multiplier": 1.2},
    "Soft Glass": {"background_color": [18, 24, 32], "text_color": [235, 245, 255], "text_shadow_color": [10, 10, 14], "background_opacity": 0.18, "text_scale_multiplier": 1.0},
    "Studio": {"background_color": [12, 22, 28], "text_color": [232, 241, 238], "text_shadow_color": [0, 0, 0], "background_opacity": 0.15, "text_scale_multiplier": 1.0, "hide_widget_outlines": True, "sharp_text_mode": True},
}

ACCESSIBILITY_PRESETS = ["Standard", "Large Text", "High Contrast", "Large + High Contrast", "Night Mode", "Matrix Mode"]
REDACTED_VALUE = "__CONFIGURED__"
SENSITIVE_KEYS = {"api_key", "fmp_api_key", "web_server_token", "tracking_number"}

GENERAL_JS = r"""
const tab=document.getElementById('tab-general');tab.innerHTML='';createTabIntro(tab,'Display','Choose a background and fine-tune how your mirror runs.');
const camera=createSection('Camera and background'),cg=document.createElement('div');cg.className='grid-2';camera.appendChild(cg);
addField(cg,'Background mode',()=>buildSelect(meta.background_mode_options,config.background_mode==='Camera'&&meta.background_mode_options.includes(`Camera ${config.camera_index}`)?`Camera ${config.camera_index}`:config.background_mode,e=>{const v=e.target.value;if(v.startsWith('Camera ')){config.background_mode='Camera';config.camera_index=parseInt(v.split(' ')[1],10)||0}else{config.background_mode=v}renderAll()}));
if(config.background_mode==='Camera')addField(cg,'Camera index',()=>buildInput('number',config.camera_index,e=>{config.camera_index=parseInt(e.target.value,10)||0}));
if(['Image','Video','YouTube'].includes(config.background_mode))addField(cg,'File path / URL',()=>buildInput('text',config.background_file,e=>{config.background_file=e.target.value}));
addField(cg,'YouTube quality',()=>buildSelect(meta.youtube_quality_options,config.youtube_quality,e=>{config.youtube_quality=e.target.value}));
if(config.background_mode==='YouTube'){
  const note=document.createElement('p');note.className='helper-text';note.textContent='Paste a YouTube video or live-stream link, then save changes to start playback.';camera.appendChild(note);
  const playback=document.createElement('p');playback.className='helper-text';playback.textContent=meta.background_status||'Waiting for a video link.';playback.setAttribute('role','status');camera.appendChild(playback);
  const check=document.createElement('button');check.className='secondary';check.textContent='Check playback';check.onclick=()=>loadState();camera.appendChild(check);
}
addField(cg,'Background rotation',()=>buildSelect([{value:'0',label:'0 degrees'},{value:'1',label:'90 degrees'},{value:'2',label:'180 degrees'},{value:'3',label:'270 degrees'}],String(config.video_rotation??0),e=>{config.video_rotation=parseInt(e.target.value,10)||0}));
addField(cg,'Background fit',()=>buildSelect([{value:'fill',label:'Fill frame'},{value:'fit',label:'Fit inside frame'}],config.background_fit_mode,e=>{config.background_fit_mode=e.target.value}));
addField(cg,'Background blur',()=>buildInput('number',config.background_blur,e=>{config.background_blur=parseInt(e.target.value,10)||0}));
addField(cg,'Background brightness',()=>buildInput('number',config.background_brightness,e=>{config.background_brightness=Number(e.target.value)},{min:0,max:2,step:0.05}));
addField(cg,'Background volume',()=>buildInput('number',config.background_volume,e=>{config.background_volume=parseInt(e.target.value,10)||0}));
addField(cg,'Mirror video',()=>buildInput('checkbox',config.mirror_video,e=>{config.mirror_video=e.target.checked}));
addField(cg,'Start in fullscreen',()=>buildInput('checkbox',config.fullscreen,e=>{config.fullscreen=e.target.checked}));
tab.appendChild(camera);
const system=createSection('System'),sg=document.createElement('div');sg.className='grid-2';system.appendChild(sg);
addField(sg,'Default timezone',()=>buildSelect(meta.timezones,config.timezone||'US/Central',e=>{config.timezone=e.target.value}));
addField(sg,'Feed refresh',()=>buildSelect(meta.feed_refresh_options,String(config.feed_refresh_interval_ms),e=>{config.feed_refresh_interval_ms=parseInt(e.target.value,10)||3600000}));
addField(sg,'Render FPS',()=>buildSelect(['15','24','30','60'],String(config.camera_fps||30),e=>{config.camera_fps=parseInt(e.target.value,10)||30}));
addField(sg,'Enable web management',()=>buildInput('checkbox',config.web_server_enabled,e=>{config.web_server_enabled=e.target.checked}));
addField(sg,'Low power mode',()=>buildInput('checkbox',config.low_power_mode,e=>{config.low_power_mode=e.target.checked}));
addField(sg,'Auto relaunch on crash',()=>buildInput('checkbox',config.auto_relaunch_on_crash,e=>{config.auto_relaunch_on_crash=e.target.checked}));
addField(sg,'Snap widgets to grid',()=>buildInput('checkbox',config.snap_to_grid,e=>{config.snap_to_grid=e.target.checked}));
addField(sg,'Active page',()=>buildSelect(meta.layout_pages,config.active_page,e=>{selectPreviewPage(e.target.value)}));
const pageNote=document.createElement('p');pageNote.className='helper-text';pageNote.textContent='Save changes to switch the displayed page. Create or remove pages in desktop Settings → Pages.';system.appendChild(pageNote);
tab.appendChild(system);
const readableRow=document.createElement('div');readableRow.className='inline-row';
const readableBtn=document.createElement('button');readableBtn.className='secondary';readableBtn.textContent='Spread across readable pages';readableBtn.onclick=()=>callAction('readable_pages');readableRow.appendChild(readableBtn);
const undoPages=document.createElement('button');undoPages.className='secondary';undoPages.textContent='Undo layout change';undoPages.onclick=()=>callAction('undo_layout');readableRow.appendChild(undoPages);system.appendChild(readableRow);
const recovery=createSection('Backup and restore');
const recoveryInfo=document.createElement('p');recoveryInfo.className='helper-text';recoveryInfo.textContent=meta.recovery_notice||'Save current settings to a file, or choose a backup to restore. Current settings are backed up before restoring.';recovery.appendChild(recoveryInfo);
const fileRow=document.createElement('div');fileRow.className='inline-row';
const createBackupBtn=document.createElement('button');createBackupBtn.textContent='Create backup…';createBackupBtn.onclick=createBackupFile;fileRow.appendChild(createBackupBtn);
const restoreFileBtn=document.createElement('button');restoreFileBtn.className='secondary';restoreFileBtn.textContent='Restore backup…';
const backupFile=document.createElement('input');backupFile.type='file';backupFile.accept='.json,application/json';backupFile.hidden=true;backupFile.setAttribute('aria-label','Choose a settings backup');backupFile.onchange=()=>{const file=backupFile.files[0];backupFile.value='';if(file)restoreBackupFile(file)};
restoreFileBtn.onclick=()=>backupFile.click();fileRow.appendChild(restoreFileBtn);fileRow.appendChild(backupFile);recovery.appendChild(fileRow);
const automaticLabel=document.createElement('p');automaticLabel.className='helper-text';automaticLabel.textContent='Automatic backups';recovery.appendChild(automaticLabel);
const backupRow=document.createElement('div');backupRow.className='inline-row';const backupSelect=buildSelect(meta.config_backups||[],'',()=>{},true,false);backupSelect.setAttribute('aria-label','Settings backup');backupRow.appendChild(backupSelect);
const restoreBtn=document.createElement('button');restoreBtn.className='secondary';restoreBtn.textContent='Restore selected backup';restoreBtn.disabled=!(meta.config_backups||[]).length;
restoreBtn.onclick=()=>{if(backupSelect.value&&window.confirm(`Restore settings from ${backupSelect.value}? Current settings will be backed up first.`))callAction('restore_backup',{name:backupSelect.value})};backupRow.appendChild(restoreBtn);recovery.appendChild(backupRow);tab.appendChild(recovery);
const profiles=createSection('Profiles');
const nameRow=document.createElement('div');nameRow.className='inline-row';const nameInput=document.createElement('input');nameInput.type='text';nameInput.value=config.active_profile_name||'default';
nameInput.setAttribute('aria-label','Profile name');const saveBtn=document.createElement('button');saveBtn.textContent='Save profile';saveBtn.onclick=()=>callAction('save_profile',{name:nameInput.value});nameRow.appendChild(nameInput);nameRow.appendChild(saveBtn);profiles.appendChild(nameRow);
const loadRow=document.createElement('div');loadRow.className='inline-row';const loadSelect=buildSelect(meta.profiles,meta.current_profile||'',()=>{},true,false);loadSelect.setAttribute('aria-label','Saved profile');const loadBtn=document.createElement('button');loadBtn.className='secondary';loadBtn.textContent='Load profile';loadBtn.onclick=()=>{if(loadSelect.value)callAction('load_profile',{name:loadSelect.value})};loadRow.appendChild(loadSelect);loadRow.appendChild(loadBtn);profiles.appendChild(loadRow);tab.appendChild(profiles);
"""

APPEARANCE_JS = r"""
const tab=document.getElementById('tab-appearance');tab.innerHTML='';createTabIntro(tab,'Style','Make your display feel at home.');
const appSection=createSection('Appearance'),grid=document.createElement('div');grid.className='grid-2';appSection.appendChild(grid);
addField(grid,'Font family',()=>buildSelect(meta.available_fonts,config.font_family,e=>{config.font_family=e.target.value}));
addField(grid,'Global text size',()=>buildInput('number',config.text_scale_multiplier,e=>{config.text_scale_multiplier=parseFloat(e.target.value)||1.0}));
addField(grid,'Background dimming',()=>buildInput('number',config.background_opacity,e=>{config.background_opacity=parseFloat(e.target.value)||0.0}));
addField(grid,'Hide widget outlines',()=>buildInput('checkbox',config.hide_widget_outlines||false,e=>{config.hide_widget_outlines=e.target.checked}));
addField(grid,'Text color',()=>{const i=document.createElement('input');i.type='color';i.value=rgbToHex(config.text_color);i.oninput=e=>{config.text_color=hexToRgb(e.target.value);setDirty()};return i});
addField(grid,'Shadow color',()=>{const i=document.createElement('input');i.type='color';i.value=rgbToHex(config.text_shadow_color);i.oninput=e=>{config.text_shadow_color=hexToRgb(e.target.value);setDirty()};return i});
addField(grid,'Background color',()=>{const i=document.createElement('input');i.type='color';i.value=rgbToHex(config.background_color);i.oninput=e=>{config.background_color=hexToRgb(e.target.value);setDirty()};return i});
tab.appendChild(appSection);
const presetSection=createSection('Presets'),pg=document.createElement('div');pg.className='grid-2';presetSection.appendChild(pg);
addField(pg,'Theme preset',()=>buildSelect(Object.keys(THEME_PRESETS),'',e=>{const p=THEME_PRESETS[e.target.value];if(p){Object.assign(config,{liquid_glass:false},JSON.parse(JSON.stringify(p)));renderAppearanceTab()}},true));
addField(pg,'Readability preset',()=>buildSelect(ACCESSIBILITY_PRESETS,'',e=>{const n=e.target.value;if(!n)return;if(n==='Night Mode'){config.text_scale_multiplier=1.0;config.text_color=[255,80,80];config.text_shadow_color=[0,0,0];config.background_opacity=Math.max(0.2,config.background_opacity||0)}else if(n==='Matrix Mode'){config.text_scale_multiplier=1.0;config.text_color=[80,255,120];config.text_shadow_color=[0,0,0];config.background_opacity=Math.max(0.25,config.background_opacity||0)}else{config.text_scale_multiplier=n.includes('Large')?1.3:1.0;if(n.includes('High Contrast')){config.text_color=[255,255,0];config.text_shadow_color=[0,0,0];config.background_opacity=Math.max(0.2,config.background_opacity||0)}}renderAppearanceTab()},true));
tab.appendChild(presetSection);
"""

WIDGETS_JS = r"""
const tab=document.getElementById('tab-widgets');tab.innerHTML='';createTabIntro(tab,'Content','Add widgets and arrange the information that matters to you.');
const templates=createDisclosure('Templates');
const applyRow=document.createElement('div');applyRow.className='inline-row';const templateSelect=buildSelect(meta.templates,'',()=>{},true,false);templateSelect.setAttribute('aria-label','Saved template');const applyBtn=document.createElement('button');applyBtn.textContent='Apply template';applyBtn.onclick=()=>{if(templateSelect.value)callAction('apply_template',{name:templateSelect.value})};applyRow.appendChild(templateSelect);applyRow.appendChild(applyBtn);templates.appendChild(applyRow);
const saveRow=document.createElement('div');saveRow.className='inline-row';const templateName=document.createElement('input');templateName.type='text';templateName.placeholder='Template name';templateName.setAttribute('aria-label','Template name');const saveTemplateBtn=document.createElement('button');saveTemplateBtn.className='secondary';saveTemplateBtn.textContent='Save as template';saveTemplateBtn.onclick=()=>callAction('save_template',{name:templateName.value});const removeTemplateBtn=document.createElement('button');removeTemplateBtn.className='danger';removeTemplateBtn.textContent='Remove template';removeTemplateBtn.onclick=()=>{if(templateSelect.value)callAction('remove_template',{name:templateSelect.value})};saveRow.appendChild(templateName);saveRow.appendChild(saveTemplateBtn);saveRow.appendChild(removeTemplateBtn);templates.appendChild(saveRow);
const manage=createSection('Add a widget');const addRow=document.createElement('div');addRow.className='inline-row';const widgetTypeSelect=buildSelect((meta.widget_types||[]).map(type=>({value:type,label:meta.widget_registry?.[type]?.display_name||humanizeKey(type)})),'',()=>{},true,false);widgetTypeSelect.setAttribute('aria-label','Widget type');const addBtn=document.createElement('button');addBtn.className='success';addBtn.textContent='Add widget';addBtn.onclick=()=>{if(widgetTypeSelect.value)callAction('add_widget',{widget_type:widgetTypeSelect.value})};addRow.appendChild(widgetTypeSelect);addRow.appendChild(addBtn);manage.appendChild(addRow);tab.appendChild(manage);
const tools=createDisclosure('Alignment tools'),bar=document.createElement('div');bar.className='inline-row';
for(const [label,handler] of [['Undo',()=>undoLayout()],['Redo',()=>redoLayout()],[multiSelect?'Move selection':'Select multiple',()=>{multiSelect=!multiSelect;renderWidgetsTab();setStatus(multiSelect?'Tap widgets to select them, then choose Move selection.':'Drag any selected widget to move the selection together.')}],['Select visible',()=>{selectedNames=new Set(sortedWidgetNames().filter(n=>previewWidgetVisible(n)&&!config.widget_positions[n].locked));multiSelect=false;renderWidgetsTab();renderPreviewWidgets()}],['Clear selection',()=>{selectedNames.clear();renderPreviewWidgets()}]]){const b=document.createElement('button');b.className='secondary';b.textContent=label;b.onclick=handler;bar.appendChild(b)}
const arrangement=buildSelect([{value:'left',label:'Align left'},{value:'center',label:'Align centers'},{value:'right',label:'Align right'},{value:'top',label:'Align top'},{value:'middle',label:'Align middles'},{value:'bottom',label:'Align bottom'},{value:'space_x',label:'Space horizontally'},{value:'space_y',label:'Space vertically'}],'',e=>{if(e.target.value)arrangePreviewSelection(e.target.value);e.target.value=''},true,false);arrangement.setAttribute('aria-label','Arrange selected widgets');bar.appendChild(arrangement);tools.appendChild(bar);const selectionHelp=document.createElement('p');selectionHelp.className='muted';selectionHelp.textContent='Ctrl+click widgets to select several, then drag any selected widget to move them together. On touch screens, choose Select multiple, tap widgets, then choose Move selection.';tools.appendChild(selectionHelp);
const widgets=createSection('Your widgets'),shell=document.createElement('div');shell.className='widget-editor';widgets.appendChild(shell);
const widgetNames=sortedWidgetNames();if(!widgetNames.includes(selectedWidgetName))selectedWidgetName=widgetNames[0]||null;
const nav=document.createElement('div');nav.className='widget-list';
for(const name of widgetNames){const item=document.createElement('button');item.className='widget-nav-item secondary';if(name===selectedWidgetName)item.classList.add('selected');item.setAttribute('aria-pressed',String(name===selectedWidgetName));const status=meta.widget_statuses?.[name]||'Ready';item.innerHTML=`<strong>${escapeHtml(widgetLabel(name))}</strong><span>${escapeHtml(status)}</span>`;item.onclick=()=>{selectedWidgetName=name;renderWidgetsTab();renderPreviewWidgets()};nav.appendChild(item)}shell.appendChild(nav);
const editor=document.createElement('div');editor.className='widget-properties';shell.appendChild(editor);
if(selectedWidgetName){const widgetName=selectedWidgetName,settings=config.widget_settings?.[widgetName]||{},layout=config.widget_positions?.[widgetName]||{};
const header=document.createElement('div');header.className='widget-header';const titleWrap=document.createElement('div');const title=document.createElement('div');title.className='widget-title';title.textContent=widgetLabel(widgetName);titleWrap.appendChild(title);const subtitle=document.createElement('div');subtitle.className='muted';subtitle.textContent=`${widgetName} | ${meta.widget_statuses?.[widgetName]||'Ready'}`;titleWrap.appendChild(subtitle);header.appendChild(titleWrap);
const headerButtons=document.createElement('div');headerButtons.className='inline-row compact';const renameInput=document.createElement('input');renameInput.type='text';renameInput.value=widgetName;renameInput.setAttribute('aria-label','Widget name');const renameBtn=document.createElement('button');renameBtn.className='secondary';renameBtn.textContent='Rename';renameBtn.onclick=()=>{if(renameInput.value&&renameInput.value!==widgetName)callAction('rename_widget',{old_name:widgetName,new_name:renameInput.value})};const removeBtn=document.createElement('button');removeBtn.className='danger';removeBtn.textContent='Remove';removeBtn.onclick=()=>callAction('remove_widget',{widget_name:widgetName});const refreshBtn=document.createElement('button');refreshBtn.className='secondary';refreshBtn.textContent='Refresh now';refreshBtn.onclick=()=>callAction('refresh_widget',{widget_name:widgetName});headerButtons.appendChild(refreshBtn);headerButtons.appendChild(renameInput);headerButtons.appendChild(renameBtn);headerButtons.appendChild(removeBtn);const actions=document.createElement('details');actions.className='widget-actions';const actionsLabel=document.createElement('summary');actionsLabel.textContent='Widget actions';actions.appendChild(actionsLabel);actions.appendChild(headerButtons);header.appendChild(actions);editor.appendChild(header);
const layoutDetails=document.createElement('details');layoutDetails.className='layout-details';const layoutTitle=document.createElement('summary');layoutTitle.textContent='Layout and visibility';layoutDetails.appendChild(layoutTitle);const lg=document.createElement('div');lg.className='grid-2';
addField(lg,'Anchor',()=>buildSelect(['nw','n','ne','w','center','e','sw','s','se'],layout.anchor||'nw',e=>{config.widget_positions[widgetName].anchor=e.target.value;renderPreviewWidgets()}));
addField(lg,'Layer',()=>buildInput('number',layout.z??0,e=>{config.widget_positions[widgetName].z=parseInt(e.target.value,10)||0;renderPreviewWidgets()}));
addField(lg,'Page',()=>buildSelect(meta.layout_pages,layout.page||'default',e=>{config.widget_positions[widgetName].page=e.target.value||'default';renderPreviewWidgets()}));
if(widgetName.split('_')[0]==='ical'&&settings.style==='Month Calendar')addField(lg,'Calendar height (% of screen)',()=>buildInput('number',Math.round(previewWidgetRect(widgetName).height*100),e=>{setCalendarPreviewHeight(widgetName,Number(e.target.value));e.target.value=Math.round(previewWidgetRect(widgetName).height*100)}));
addField(lg,'Fixed text area',()=>buildInput('checkbox',layout.fixed_size||false,e=>{config.widget_positions[widgetName].fixed_size=e.target.checked;config.widget_positions[widgetName].fit_scale_x=1;config.widget_positions[widgetName].fit_scale_y=1}));
addField(lg,'Area width (%)',()=>buildInput('number',Math.round((layout.width||0.18)*100),e=>{config.widget_positions[widgetName].width=Math.max(2,Math.min(100,Number(e.target.value)||18))/100}));
addField(lg,'Area height (%)',()=>buildInput('number',Math.round((layout.height||0.08)*100),e=>{config.widget_positions[widgetName].height=Math.max(2,Math.min(100,Number(e.target.value)||8))/100}));
addField(lg,'Minimum text size before fitting (pt, 0 = automatic)',()=>buildInput('number',settings.minimum_text_size||0,e=>{settings.minimum_text_size=Math.max(0,Math.min(36,Number(e.target.value)||0))}));
addField(lg,'Group (move together)',()=>buildInput('text',layout.group||'',e=>{config.widget_positions[widgetName].group=e.target.value}));
addField(lg,'Lock widget',()=>buildInput('checkbox',layout.locked,e=>{config.widget_positions[widgetName].locked=e.target.checked;renderPreviewWidgets()}));
addField(lg,'Conditional visibility',()=>buildInput('checkbox',layout.visibility_rules?.enabled,e=>{config.widget_positions[widgetName].visibility_rules=config.widget_positions[widgetName].visibility_rules||{};config.widget_positions[widgetName].visibility_rules.enabled=e.target.checked}));
addField(lg,'Visible from',()=>buildInput('text',layout.visibility_rules?.start_time||'',e=>{config.widget_positions[widgetName].visibility_rules=config.widget_positions[widgetName].visibility_rules||{};config.widget_positions[widgetName].visibility_rules.start_time=e.target.value}));
addField(lg,'Visible to',()=>buildInput('text',layout.visibility_rules?.end_time||'',e=>{config.widget_positions[widgetName].visibility_rules=config.widget_positions[widgetName].visibility_rules||{};config.widget_positions[widgetName].visibility_rules.end_time=e.target.value}));
addField(lg,'Days',()=>buildInput('text',(layout.visibility_rules?.days||[]).join(', '),e=>{config.widget_positions[widgetName].visibility_rules=config.widget_positions[widgetName].visibility_rules||{};config.widget_positions[widgetName].visibility_rules.days=e.target.value.split(',').map(v=>v.trim()).filter(Boolean)}));layoutDetails.appendChild(lg);
const settingsTitle=document.createElement('h3');settingsTitle.textContent='Content';editor.appendChild(settingsTitle);
const sg=document.createElement('div');sg.className='grid-2';
const isSports=widgetName.split('_')[0]==='sports',isCalendar=['ical','dailyagenda','commute'].includes(widgetName.split('_')[0]),isRadar=widgetName.split('_')[0]==='weatherradar';
if(isSports)editor.appendChild(createSportsEditor(settings,widgetName));
if(isCalendar)editor.appendChild(createCalendarEditor(settings,widgetName));
if(isRadar)addField(sg,'Radar',()=>buildSelect(meta.radar_sources||[],settings.source||'national',e=>{settings.source=e.target.value}));
for(const key of Object.keys(settings).sort()){
  if(key==='minimum_text_size'||(isSports&&key==='configs')||(isRadar&&key==='source')||(isCalendar&&['feeds','urls'].includes(key)))continue;
  if(key==='timezone'){addField(sg,'Timezone',()=>buildSelect([{value:'',label:'Use application timezone'},...(meta.timezones||[])],settings.timezone||'',e=>{settings.timezone=e.target.value}));continue}
  addField(sg,humanizeKey(key),()=>isSports&&key==='style'?buildSelect(['Normal','Ticker'],settings[key],e=>{settings[key]=e.target.value}):createGenericValueEditor(settings[key],newValue=>{config.widget_settings[widgetName][key]=newValue},{forceJson:key==='feeds',key:`${widgetName}.${key}`}))
}
editor.appendChild(sg);editor.appendChild(layoutDetails)
}else{const empty=document.createElement('p');empty.className='empty-state';empty.textContent='Your display has no widgets yet. Choose a widget type above to get started.';editor.appendChild(empty)}
tab.appendChild(widgets);tab.appendChild(tools.parentElement);tab.appendChild(templates.parentElement);
"""

REMOTE_AUDIO_JS = r"""
const tab=document.getElementById('tab-remote-audio');tab.innerHTML='';
createTabIntro(tab,'Remote Audio','Play audio sent over your local network through the mirror computer’s default speakers.');
const settings=config.remote_audio||(config.remote_audio={});
for(const [kind,title,program,description] of [
  ['airplay','AirPlay','uxplay','Receives audio from Apple devices. Mirrored video stays hidden.'],
  ['cast','Google Cast (experimental)','openchromecast','VLC for Android has been verified. Many Google apps reject PC receivers.']
]){
  const section=createSection(title),grid=document.createElement('div');grid.className='grid-2';section.appendChild(grid);
  addField(grid,`Allow ${title} audio`,()=>buildInput('checkbox',settings[`${kind}_enabled`]||false,e=>{settings[`${kind}_enabled`]=e.target.checked}));
  addField(grid,'Name shown to devices',()=>buildInput('text',settings[`${kind}_name`]||'Magic Mirror',e=>{settings[`${kind}_name`]=e.target.value}));
  addField(grid,`Path to ${program}`,()=>buildInput('text',settings[`${kind}_executable`]||'',e=>{settings[`${kind}_executable`]=e.target.value}));
  const status=meta.remote_audio_status?.[kind]||{state:'off',detail:'Disabled'};
  const note=document.createElement('p');note.className='helper-text';note.textContent=`Status: ${status.state} — ${status.detail} ${description} Leave the program path blank if it is on PATH.`;section.appendChild(note);
  const receiver=meta.remote_audio_receivers?.[kind];
  if(receiver){
    const downloads=document.createElement('div');downloads.className='inline-row';
    for(const link of receiver.links||[]){const anchor=document.createElement('a');anchor.textContent=link.label;anchor.href=link.url;anchor.target='_blank';anchor.rel='noopener noreferrer';downloads.appendChild(anchor)}
    section.appendChild(downloads);
    const setup=document.createElement('p');setup.className='helper-text';setup.textContent=receiver.setup_note;section.appendChild(setup);
  }
  tab.appendChild(section);
}
const refresh=document.createElement('button');refresh.className='secondary';refresh.textContent='Refresh receiver status';refresh.onclick=()=>loadState();tab.appendChild(refresh);
"""

DIAGNOSTICS_JS = r"""
const tab=document.getElementById('tab-diagnostics');tab.innerHTML='';createTabIntro(tab,'System','Keep an eye on your display and widget health.');const section=createSection('Diagnostics');const pre=document.createElement('pre');pre.textContent=(meta.diagnostics_lines||[]).join('\n');section.appendChild(pre);const row=document.createElement('div');row.className='inline-row';row.style.marginTop='16px';const refreshBtn=document.createElement('button');refreshBtn.className='secondary';refreshBtn.textContent='Refresh diagnostics';refreshBtn.onclick=()=>loadState();row.appendChild(refreshBtn);section.appendChild(row);tab.appendChild(section);
const release=createSection(`What's new in ${meta.version||'this version'}`);const notes=document.createElement('ul');for(const note of meta.release_notes||[]){const item=document.createElement('li');item.textContent=note;notes.appendChild(item)}release.appendChild(notes);tab.appendChild(release);
"""

HTML_TEMPLATE = r"""
<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>MagicMirror · Display Studio</title>
<style>
:root{color-scheme:light dark;--bg:#f5f5f7;--panel:#f5f5f7;--panel2:#fff;--panel3:#fafafa;--line:#dedee3;--control-line:#85858e;--text:#1d1d1f;--muted:#62626b;--accent:#0066cc;--accent-hi:#0058b2;--accent-text:#0066cc;--selection:#e8f1fc;--selection-line:#9cbfe7;--button:#e9e9ed;--button-hover:#dddde3;--danger:#b42327;--danger-bg:#fff0f0;--danger-line:#e0b0b2;--warn:#82580a;--focus:#0066cc;--shadow:0 2px 10px rgba(0,0,0,.025)}
@media(prefers-color-scheme:dark){:root{--bg:#161618;--panel:#1a1a1d;--panel2:#222225;--panel3:#29292d;--line:#3a3a40;--control-line:#797981;--text:#f5f5f7;--muted:#b5b5bf;--accent:#0069d9;--accent-hi:#0063ce;--accent-text:#8ec5ff;--selection:#213550;--selection-line:#527fb4;--button:#333338;--button-hover:#404047;--danger:#ffb1b4;--danger-bg:#402528;--danger-line:#94565d;--warn:#f0c674;--focus:#8ec5ff;--shadow:0 2px 10px rgba(0,0,0,.1)}}
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif;font-size:.875rem;line-height:1.5;background:var(--bg);color:var(--text);height:100vh;height:100dvh;display:flex;flex-direction:column;-webkit-font-smoothing:antialiased}
header{display:flex;justify-content:space-between;align-items:center;gap:20px;padding:18px 28px;border-bottom:1px solid var(--line);background:var(--panel2)}
.brand{display:flex;flex-direction:column;gap:2px;min-width:0}.brand strong{font-size:1.1875rem;letter-spacing:-.5px;font-weight:650}.brand span{color:var(--muted);font-size:.8125rem}
#container{flex:1;display:grid;grid-template-columns:minmax(300px,1fr) minmax(560px,1fr);min-height:0}
#preview-pane{position:relative;min-width:0;overflow:hidden;background:#09090b;display:flex;align-items:center;justify-content:center;border-right:1px solid var(--line)}
#preview-img{width:100%;height:100%;max-width:100%;max-height:100%;object-fit:contain}#overlay{position:absolute;pointer-events:auto}
.resize-handle{position:absolute;right:0;bottom:0;width:28px;height:28px;min-height:28px!important;padding:0!important;cursor:nwse-resize;border:0;border-radius:5px;background:#0066cc;color:white;touch-action:none}.widget-box.blocked{border:3px solid #ff825f}.widget-box{position:absolute;display:flex;align-items:center;justify-content:center;min-width:0;min-height:0;padding:0;border:1px solid #74b8ff;border-radius:7px;background:rgba(0,74,151,.65);color:#fff;font-size:.75rem;cursor:move;pointer-events:auto;user-select:none;overflow:hidden;white-space:nowrap;touch-action:none}
.widget-box.locked{cursor:default;border-style:dashed;border-color:#f0c674;background:rgba(86,60,16,.75)}.widget-box.active{border:2px solid #fff;background:rgba(0,74,151,.85)}.widget-box:focus-visible{outline:3px solid #fff;outline-offset:3px}
.preview-note{position:absolute;left:24px;bottom:22px;right:24px;color:#ededf3;font-size:.8125rem;pointer-events:none;line-height:1.6;text-align:center}.preview-note span{display:inline-block;background:rgba(28,28,31,.94);border:1px solid #55555e;border-radius:10px;padding:10px 16px;box-shadow:0 4px 16px #0003}
.preview-error{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;padding:36px;text-align:center;color:#d9d9e1;background:#161618}.preview-error[hidden]{display:none}
#settings-pane{display:flex;flex-direction:column;min-width:0;min-height:0;background:var(--panel)}
.tabs{display:flex;gap:5px;padding:14px 24px;border-bottom:1px solid var(--line);background:var(--panel2);overflow-x:auto}
button{min-height:40px;border:1px solid transparent;border-radius:9px;padding:9px 16px;cursor:pointer;background:var(--accent);color:#fff;font:inherit;font-weight:600;line-height:1.4;transition:background-color .15s ease,border-color .15s ease}
button:hover{background:var(--accent-hi)}button.secondary{background:var(--button);color:var(--text)}button.secondary:hover{background:var(--button-hover)}button.danger{background:var(--danger-bg);border-color:var(--danger-line);color:var(--danger)}button.danger:hover{border-color:var(--danger)}button.success{background:var(--accent)}button.success:hover{background:var(--accent-hi)}
button:focus-visible,summary:focus-visible{outline:3px solid var(--focus);outline-offset:3px}button:disabled,button:disabled:hover{background:var(--button);border-color:var(--line);color:var(--muted);cursor:default}
.tab-btn{flex:1 0 auto;white-space:nowrap;background:transparent;color:var(--muted);border:1px solid transparent;padding:9px 12px;font-weight:550}.tab-btn:hover{background:var(--button);color:var(--text)}.tab-btn.active{color:var(--accent-text);border-color:var(--selection-line);background:var(--selection);font-weight:650}
#settings-content{flex:1;min-height:0;overflow:auto;padding:28px;scrollbar-gutter:stable}#settings-footer{display:flex;justify-content:space-between;align-items:center;gap:20px;padding:18px 26px;border-top:1px solid var(--line);background:var(--panel2)}
#settings-footer>div{display:flex;flex-direction:column;gap:4px;min-width:0}#settings-footer>button{flex-shrink:0}#status:empty{display:none}#dirty-indicator{color:var(--muted);font-size:.8125rem}#dirty-indicator.changed{color:var(--warn)}#dirty-indicator.changed:before{content:'●';font-size:9px;margin-right:7px}
.tab-panel{display:none}.tab-panel.active{display:block}.tab-intro{margin:0 2px 24px}.tab-intro h1{font-size:1.75rem;line-height:1.2;letter-spacing:-.8px;font-weight:650;margin:0 0 8px}.tab-intro p{margin:0;color:var(--muted);font-size:.875rem;max-width:48ch}
.section{background:var(--panel2);border:1px solid var(--line);border-radius:15px;padding:22px;margin-bottom:20px;box-shadow:var(--shadow)}.section:last-child{margin-bottom:0}.section h2{margin:0 0 20px;font-size:1rem;letter-spacing:-.2px;font-weight:650}.section h3,.widget-properties h3{margin:22px 0 14px;font-size:.875rem;font-weight:650;color:var(--text)}
.grid-2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px 18px}.form-group{min-width:0;margin-bottom:18px}.grid-2 .form-group{margin:0}label{display:block;margin-bottom:8px;color:var(--muted);font-size:.8125rem;font-weight:500;line-height:1.4}
input[type=text],input[type=password],input[type=number],select,textarea{width:100%;min-width:0;min-height:42px;padding:10px 12px;border:1px solid var(--control-line);border-radius:8px;background:var(--panel3);color:var(--text);font:inherit;line-height:1.4}input::placeholder,textarea::placeholder{color:var(--muted);opacity:1}input:focus,select:focus,textarea:focus{outline:3px solid var(--focus);outline-offset:2px;border-color:var(--focus)}textarea{min-height:110px;resize:vertical}
.form-group input[type=checkbox]{width:20px;height:20px;accent-color:var(--accent);margin:0;cursor:pointer}.form-group:has(>input[type=checkbox]){display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:44px;padding:8px 0;border-top:1px solid var(--line)}.form-group:has(>input[type=checkbox]) label{display:flex;align-items:center;min-height:44px;margin:0;flex:1;cursor:pointer;color:var(--text)}
.form-group input[type=color]{width:100%;min-height:42px;border:1px solid var(--control-line);border-radius:8px;background:var(--panel3);padding:5px;cursor:pointer}
.inline-row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:12px}.inline-row>*{flex:1;min-width:0}.inline-row>button{flex:0 0 auto}.inline-row>input,.inline-row>select{min-width:130px;width:auto;flex:1 1 140px}.header-actions{flex:0 0 auto;margin:0;gap:8px}
.widget-editor{display:grid;grid-template-columns:140px minmax(0,1fr);gap:20px;min-height:360px}.widget-list{display:flex;flex-direction:column;gap:7px;border-right:1px solid var(--line);padding-right:16px}.widget-nav-item{display:flex;flex-direction:column;align-items:flex-start;text-align:left;gap:5px;padding:12px;min-width:0;overflow-wrap:anywhere}.widget-nav-item strong,.widget-nav-item span{max-width:100%}.widget-nav-item strong{font-size:.875rem;font-weight:600}.widget-nav-item span{font-size:.75rem;color:var(--muted);font-weight:400}.widget-nav-item.selected{background:var(--selection);border-color:var(--selection-line);color:var(--accent-text)}.widget-nav-item.selected:hover{background:var(--selection)}.widget-properties{min-width:0}
.widget-header{display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:16px;margin-bottom:18px}.widget-header .compact{width:100%;margin-top:0}.widget-header .compact input{min-width:110px;flex:1}.widget-title{font-size:1.125rem;font-weight:650;letter-spacing:-.3px}.muted{color:var(--muted);font-size:.8125rem;line-height:1.5}
.layout-details{margin-top:24px;border-top:1px solid var(--line);padding-top:8px}.layout-details summary{min-height:44px;padding:12px 0;font-weight:600;cursor:pointer}.layout-details[open] summary{margin-bottom:14px}.helper-text,.empty-state{font-size:.8125rem;color:var(--muted);line-height:1.6;margin:0 0 16px}.league-row{border:1px solid var(--line);border-radius:10px;padding:16px;margin-bottom:14px;background:var(--panel3)}.league-fields{display:grid;grid-template-columns:1fr 1.4fr;gap:14px}.league-row .form-group{margin-bottom:0}.league-row .danger{font-size:.8125rem;padding:8px 12px}.field-error{color:var(--danger);font-size:.8125rem;line-height:1.5;margin-top:8px}.field-error:empty{display:none}[aria-invalid=true]{border-color:var(--danger)!important}
pre{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;word-break:break-word;background:var(--panel3);border:1px solid var(--line);border-radius:9px;padding:16px;font-size:.8125rem;line-height:1.7;font-family:ui-monospace,"Cascadia Code",Consolas,monospace}
#container.streaming{grid-template-columns:1fr}#fullscreen-modal{position:fixed;inset:0;background:#000;z-index:9999;align-items:center;justify-content:center}#fullscreen-modal[hidden]{display:none}#fullscreen-modal:not([hidden]){display:flex}#fullscreen-close{position:absolute;right:24px;top:24px;z-index:1;background:#303036;color:#fff;border-color:#73737d}#fullscreen-img{width:100%;height:100%;object-fit:contain}
@media(max-width:1300px){.widget-editor{grid-template-columns:1fr}.widget-list{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));border-right:0;border-bottom:1px solid var(--line);padding:0 0 16px;max-height:210px;overflow:auto}}
@media(max-width:1000px){body{height:auto;min-height:100dvh}#container{display:flex;flex-direction:column;flex:1}#preview-pane{height:40vh;min-height:220px;border-right:0;border-bottom:1px solid var(--line)}#settings-pane{min-height:60vh;flex:1}#settings-content{overflow:visible;padding:24px}#settings-footer{position:sticky;bottom:0;z-index:4;box-shadow:0 -4px 16px #0001}#container.streaming #preview-pane{height:calc(100dvh - 100px);flex:1}.tabs{position:sticky;top:0;z-index:4}.widget-editor{grid-template-columns:190px minmax(0,1fr)}.widget-list{display:flex;border-right:1px solid var(--line);border-bottom:0;padding:0 16px 0 0;max-height:none;overflow:visible}}
@media(max-width:600px){header{padding:16px;align-items:flex-start;flex-direction:column;gap:14px}.header-actions{width:100%;gap:6px}.header-actions>button{flex:1;padding:10px 8px;font-size:.8125rem}button{min-height:44px}input[type=text],input[type=password],input[type=number],select,textarea{min-height:44px;font-size:1rem}#settings-content{padding:22px 16px}.tab-intro{margin-bottom:22px}.tab-intro h1{font-size:1.625rem}.section{padding:18px;margin-bottom:16px;border-radius:13px}.tabs{padding:12px}.tab-btn{padding:10px 6px}.grid-2,.league-fields{grid-template-columns:1fr;gap:18px}.widget-editor{grid-template-columns:1fr}.widget-list{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));border-right:0;border-bottom:1px solid var(--line);padding:0 0 16px;max-height:210px;overflow:auto}#settings-footer{padding:14px 16px;padding-bottom:max(14px,env(safe-area-inset-bottom));gap:12px}#settings-footer>button{padding:11px 13px}#preview-pane{height:31vh;min-height:180px}.preview-note{left:12px;bottom:12px;right:12px}.preview-note span{font-size:.75rem;padding:8px 10px}.inline-row>button{flex:1 1 auto}}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{transition:none!important;scroll-behavior:auto!important}}
@media(prefers-contrast:more){:root{--line:var(--control-line);--muted:var(--text);--selection-line:var(--accent-text)}button{border-color:currentColor}}
@media(forced-colors:active){.tab-btn.active,.widget-nav-item.selected{outline:2px solid Highlight;outline-offset:-2px}.widget-box{background:Canvas;color:CanvasText}.widget-box.active{outline:2px solid Highlight}}
__STUDIO_CSS__
</style></head><body>
<header><div class="brand"><div class="brand-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="3" y="3" width="18" height="15" rx="3"/><path d="M9 22h6M12 18v4M7 7h4v7H7zM14 7h3M14 11h3"/></svg></div><div class="brand-copy"><strong>MagicMirror</strong><span class="brand-kicker">Display Studio</span></div></div><div class="inline-row header-actions"><button id="start-stream-btn" class="secondary" onclick="startStream()">Live preview</button><button id="stop-stream-btn" class="secondary" onclick="stopStream()" style="display:none">Stop preview</button><button class="secondary" onclick="refreshPreview()">Refresh preview</button><button id="fullscreen-open" class="secondary" onclick="openFullscreen()">Full screen</button></div></header>
<div id="container">
    <div class="tabs" role="tablist" aria-label="Display settings">
      <button id="nav-general" class="tab-btn active" role="tab" aria-selected="true" aria-controls="tab-general" data-tab="general" onclick="switchTab('general')"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" aria-hidden="true"><rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8M12 17v4"/></svg><span>Display</span></button>
      <button id="nav-appearance" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-appearance" tabindex="-1" data-tab="appearance" onclick="switchTab('appearance')"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 3v18M12 7h6M12 12h9M12 17h6"/></svg><span>Style</span></button>
      <button id="nav-widgets" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-widgets" tabindex="-1" data-tab="widgets" onclick="switchTab('widgets')"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><path d="M14 17.5h7M17.5 14v7"/></svg><span>Content</span></button>
      <button id="nav-remote-audio" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-remote-audio" tabindex="-1" data-tab="remote-audio" onclick="switchTab('remote-audio')"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" aria-hidden="true"><path d="M4 10h4l5-5v14l-5-5H4zM17 8a6 6 0 0 1 0 8M20 5a10 10 0 0 1 0 14"/></svg><span>Audio</span></button>
      <button id="nav-diagnostics" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-diagnostics" tabindex="-1" data-tab="diagnostics" onclick="switchTab('diagnostics')"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" aria-hidden="true"><path d="M3 12h4l3-8 4 16 3-8h4"/></svg><span>System</span></button>
    </div>
  <main id="preview-workspace" aria-label="Display preview">
    <div class="workspace-heading"><div><div class="eyebrow">Your workspace</div><h1>Your display</h1><p>A clear view of what matters.</p></div><div class="page-control"><label for="preview-page">Display page</label><select id="preview-page" onchange="selectPreviewPage(this.value);setDirty();renderAll()" disabled><option>Loading…</option></select></div></div>
    <div class="display-stage">

  <div id="preview-pane">
    <img id="preview-img" src="/api/preview" alt="Current Magic Mirror display">
    <div id="preview-error" class="preview-error" role="status" hidden>Preview unavailable. Check that Magic Mirror is running, then refresh the preview.</div>
    <div id="overlay" aria-label="Widget positions" hidden></div>
    <div class="preview-note"><span id="preview-hint">Ctrl+click to select several, then drag to move together. Save when you’re ready.</span></div>
  </div>
    </div>
    <div class="preview-toolbar"><div class="mode-switch" role="group" aria-label="Preview mode"><button id="mode-preview" aria-pressed="true" onclick="setPreviewEditing(false)">Preview</button><button id="mode-edit" aria-pressed="false" onclick="setPreviewEditing(true)">Edit layout</button></div><p id="workspace-hint" role="status">Preview updates every 10 seconds.</p></div>
    <div class="preview-caption"><span id="display-summary">Connecting to your display…</span><span id="app-version"></span></div>
  </main>
  <div id="settings-pane">
    <div id="settings-content">
      <div id="tab-general" class="tab-panel active" role="tabpanel" aria-labelledby="nav-general"><span class="muted">Loading settings...</span></div>
      <div id="tab-appearance" class="tab-panel" role="tabpanel" aria-labelledby="nav-appearance"></div>
      <div id="tab-widgets" class="tab-panel" role="tabpanel" aria-labelledby="nav-widgets"></div>
      <div id="tab-remote-audio" class="tab-panel" role="tabpanel" aria-labelledby="nav-remote-audio"></div>
      <div id="tab-diagnostics" class="tab-panel" role="tabpanel" aria-labelledby="nav-diagnostics"></div>
    </div>
    <div id="settings-footer"><div><span id="status" class="muted" role="status" aria-live="polite"></span><span id="dirty-indicator">Loading settings…</span></div><button id="save-config-btn" onclick="saveConfig()" disabled>Save changes</button></div>
  </div>
</div>
<div id="fullscreen-modal" role="dialog" aria-modal="true" aria-label="Full screen display preview" hidden><button id="fullscreen-close" onclick="closeFullscreen()">Close preview</button><img id="fullscreen-img" alt="Full screen Magic Mirror display"></div>
<script>
const THEME_PRESETS=__THEME_PRESETS__,ACCESSIBILITY_PRESETS=__ACCESSIBILITY_PRESETS__;
const SPORTS_LEAGUES=[{value:'nfl',label:'NFL'},{value:'nba',label:'NBA'},{value:'mlb',label:'MLB'},{value:'nhl',label:'NHL'},{value:'ncaaf',label:'College football'},{value:'ncaamb',label:'College basketball'}];
let state=null,config={},meta={},draggedEl=null,dragState=null,streamInterval=null,fullscreenInterval=null,activeTab='general',selectedWidgetName=null,dirty=false,busy=false,fieldId=0;
const invalidDrafts=new Map();
let previewRects={},selectedNames=new Set(),layoutUndo=[],layoutRedo=[],multiSelect=false,previewEditing=false;
function layoutSnapshot(){return JSON.parse(JSON.stringify({positions:config.widget_positions||{},rects:previewRects}))}
function recordLayout(before){if(JSON.stringify(before)===JSON.stringify(layoutSnapshot()))return;layoutUndo.push(before);if(layoutUndo.length>50)layoutUndo.shift();layoutRedo=[]}
function restoreLayout(snapshot){config.widget_positions=JSON.parse(JSON.stringify(snapshot.positions));previewRects=JSON.parse(JSON.stringify(snapshot.rects));setDirty();renderPreviewWidgets()}
function undoLayout(){if(busy||draggedEl||!layoutUndo.length)return;layoutRedo.push(layoutSnapshot());restoreLayout(layoutUndo.pop())}
function redoLayout(){if(busy||draggedEl||!layoutRedo.length)return;layoutUndo.push(layoutSnapshot());restoreLayout(layoutRedo.pop())}

const img=document.getElementById('preview-img'),overlay=document.getElementById('overlay');
function updatePreviewMode(){
  overlay.hidden=!previewEditing||!!streamInterval;
  document.getElementById('mode-preview').setAttribute('aria-pressed',String(!previewEditing));
  document.getElementById('mode-edit').setAttribute('aria-pressed',String(previewEditing));
  const displayedPage=meta.active_page??meta.widget_bounds?.page??config.active_page??'default';
  const pending=(config.active_page||'default')!==displayedPage;
  document.getElementById('workspace-hint').textContent=pending?'Save changes to display the selected page.':streamInterval?'Live preview · Updates every half second':previewEditing?'Drag to move · Arrow keys to nudge · Corner to resize':'Preview updates every 10 seconds.';
}
function setPreviewEditing(value){
  if(busy)return;
  cancelDrag();previewEditing=!!value;
  updatePreviewMode();resizeOverlay();
}
function updateWorkspace(){
  const picker=document.getElementById('preview-page');picker.innerHTML='';
  for(const page of meta.layout_pages||[config.active_page||'default']){
    const option=document.createElement('option');option.value=typeof page==='object'?page.value:page;option.textContent=typeof page==='object'?page.label:humanizeKey(page);picker.appendChild(option);
  }
  picker.value=config.active_page||'default';picker.disabled=!state||busy;
  const count=sortedWidgetNames().filter(name=>(config.widget_positions[name].page||'default')===(config.active_page||'default')).length;
  document.getElementById('display-summary').textContent=`${count} widget${count===1?'':'s'} · ${humanizeKey(config.active_page||'default')}`;
  updatePreviewMode();
}
function setStatus(message,error=false){
  const status=document.getElementById('status');status.textContent=message||'';status.style.color=error?'var(--danger)':'var(--muted)';
}
function updateSaveButton(){document.getElementById('save-config-btn').disabled=busy||!state||!dirty}
function setBusy(value){busy=value;document.getElementById('settings-content').inert=value;document.querySelector('.tabs').inert=value;document.getElementById('preview-page').disabled=value||!state;updateSaveButton()}
function setDirty(value=true){
  if(value&&!dirty)setStatus('');
  dirty=value;const indicator=document.getElementById('dirty-indicator');
  indicator.textContent=value?'Unsaved changes':'All changes saved';indicator.classList.toggle('changed',value);updateSaveButton();
}
function rgbToHex(rgb){if(!Array.isArray(rgb)||rgb.length<3)return'#000000';return'#'+rgb.slice(0,3).map(n=>Math.round(Math.max(0,Math.min(255,Number(n)||0))).toString(16).padStart(2,'0')).join('')}
function hexToRgb(hex){const match=/^#?([a-f0-9]{2})([a-f0-9]{2})([a-f0-9]{2})$/i.exec(hex||'');return match?match.slice(1).map(v=>parseInt(v,16)):[0,0,0]}
function humanizeKey(value){return String(value||'').replace(/_/g,' ').replace(/\b\w/g,c=>c.toUpperCase())}
function widgetLabel(name){const match=/^(.+)_([0-9]+)$/.exec(name),type=match?match[1]:name;const label=meta.widget_registry?.[type]?.display_name;return label?`${label}${match?' '+match[2]:''}`:humanizeKey(name)}
function escapeHtml(value){return String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
async function fetchJson(url,options={}){
  const response=await fetch(url,{...options,signal:AbortSignal.timeout(20000)});
  if(!response.ok){const body=await response.text();let message=body;try{message=JSON.parse(body).error||body}catch(_){}throw new Error(message||`${response.status} ${response.statusText}`)}
  return response.json();
}
async function loadState({replaceConfig=false}={}){
  try{
    const next=await fetchJson('/api/state');state=next;meta=next.meta;
    if(replaceConfig||!dirty){config=next.config;previewRects={};invalidDrafts.clear();setDirty(false)}
    const versionLabel=document.getElementById("app-version");if(versionLabel)versionLabel.textContent=`Version ${meta.version||""}`;
    renderAll();return true;
  }catch(error){setStatus(`Could not load settings: ${error.message}`,true);return false}
}
async function saveConfig(){
  if(busy||!state)return false;
  if(invalidDrafts.size){setStatus('Fix the highlighted fields before saving. Your edits have been kept.',true);document.querySelector('[aria-invalid="true"]')?.focus();return false}
  if(!dirty)return true;
  setBusy(true);setStatus('Saving changes…');
  try{
    await fetchJson('/api/config',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(config)});
    setDirty(false);const refreshed=await loadState({replaceConfig:true});
    setStatus(refreshed?'Changes saved.': 'Changes saved, but settings could not be refreshed. Refresh the page to reconnect.',!refreshed);
    refreshPreview();return true;
  }catch(error){setStatus(`Could not save: ${error.message}. Your edits have been kept.`,true);return false}
  finally{setBusy(false)}
}
async function createBackupFile(){
  if(busy||!state)return false;
  if(invalidDrafts.size){setStatus('Fix the highlighted fields before creating a backup.',true);return false}
  setBusy(true);
  try{
    // Open the chooser during the click, before awaiting the download.
    const file=window.showSaveFilePicker?await window.showSaveFilePicker({suggestedName:`MagicMirror-backup-${new Date().toISOString().slice(0,10)}.json`,types:[{description:'MagicMirror backup',accept:{'application/json':['.json']}}]}):null;
    const result=await fetchJson('/api/backup/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({config})});
    const data=new Blob([JSON.stringify(result.config,null,4)],{type:'application/json'});
    if(file){const stream=await file.createWritable();try{await stream.write(data);await stream.close()}catch(error){await stream.abort().catch(()=>{});throw error}}
    else{const url=URL.createObjectURL(data),link=document.createElement('a');link.href=url;link.download=result.filename;document.body.appendChild(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),60000)}
    setStatus(file?'Backup saved.':'Backup download started. Check your browser downloads.');return true;
  }catch(error){if(error.name!=='AbortError')setStatus(`Could not create backup: ${error.message}`,true);return false}
  finally{setBusy(false)}
}
async function restoreBackupFile(file){
  if(busy||!state)return false;
  setBusy(true);
  let candidate;
  try{
    if(file.size>1024*1024)throw new Error('Choose a settings backup smaller than 1 MB.');
    candidate=JSON.parse((await file.text()).replace(/^\uFEFF/,''));
    const result=await fetchJson('/api/backup/validate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({config:candidate})});
    if(!window.confirm(`Restore ${file.name} with ${result.widget_count} widgets? Current settings will be backed up first.`))return false;
  }catch(error){setStatus(`Could not read backup: ${error.message}. Your settings have not changed.`,true);return false}
  finally{setBusy(false)}
  return callAction('restore_backup_file',{name:file.name,config:candidate});
}
async function callAction(action,payload={}){
  if(busy||!state)return false;
  if(dirty&&!await saveConfig())return false;
  setBusy(true);setStatus('Updating your display…');
  try{
    const result=await fetchJson('/api/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,payload})});
    if(action!=='refresh_widget'){layoutUndo=[];layoutRedo=[];selectedNames.clear()}
    const refreshed=await loadState({replaceConfig:true});
    if(refreshed)setStatus(result.message||'Display updated.');
    refreshPreview();return true;
  }catch(error){setStatus(`Could not ${action.replace(/_/g,' ')}: ${error.message}`,true);return false}
  finally{setBusy(false)}
}
function switchTab(tab){
  if(busy)return;activeTab=tab;
  document.querySelectorAll('.tab-btn').forEach(button=>{const selected=button.dataset.tab===tab;button.classList.toggle('active',selected);button.setAttribute('aria-selected',String(selected));button.tabIndex=selected?0:-1});
  document.querySelectorAll('.tab-panel').forEach(panel=>panel.classList.toggle('active',panel.id===`tab-${tab}`));
  if(state)renderActiveTab();
}
function refreshPreview(){
  const source=`/api/preview?t=${Date.now()}`;img.src=source;
  if(!document.getElementById('fullscreen-modal').hidden)document.getElementById('fullscreen-img').src=source;
}
function openFullscreen(){
  const modal=document.getElementById('fullscreen-modal');if(!modal.hidden)return;modal.hidden=false;
  document.querySelector('header').inert=true;document.getElementById('container').inert=true;
  refreshPreview();fullscreenInterval=setInterval(refreshPreview,1000);document.getElementById('fullscreen-close').focus();
}
function closeFullscreen(){
  const modal=document.getElementById('fullscreen-modal');if(modal.hidden)return;modal.hidden=true;
  document.querySelector('header').inert=false;document.getElementById('container').inert=false;
  if(fullscreenInterval)clearInterval(fullscreenInterval);fullscreenInterval=null;document.getElementById('fullscreen-open').focus();
}
function startStream(){
  if(streamInterval)return;img.style.visibility='';refreshPreview();streamInterval=setInterval(refreshPreview,500);
  document.getElementById('start-stream-btn').style.display='none';document.getElementById('stop-stream-btn').style.display='inline-block';
  document.getElementById('settings-pane').style.display='none';document.getElementById('container').classList.add('streaming');
  document.getElementById('preview-hint').textContent='Live preview · Updates every half second';overlay.innerHTML='';updatePreviewMode();
}
function stopStream(){
  if(streamInterval)clearInterval(streamInterval);streamInterval=null;
  document.getElementById('start-stream-btn').style.display='inline-block';document.getElementById('stop-stream-btn').style.display='none';
  document.getElementById('settings-pane').style.display='flex';document.getElementById('container').classList.remove('streaming');
  document.getElementById('preview-hint').textContent='Drag a widget to arrange your display. Save when you’re ready.';updatePreviewMode();resizeOverlay();
}
function resizeOverlay(){
  if(!img.complete||img.naturalWidth===0)return;
  const element=document.getElementById('preview-pane'),pane={width:element.clientWidth,height:element.clientHeight},ratio=img.naturalWidth/img.naturalHeight;
  const width=Math.min(pane.width,pane.height*ratio),height=width/ratio;
  overlay.style.width=`${width}px`;overlay.style.height=`${height}px`;overlay.style.left=`${(pane.width-width)/2}px`;overlay.style.top=`${(pane.height-height)/2}px`;
  if(!streamInterval&&!draggedEl)renderPreviewWidgets();
}
function sortedWidgetNames(){return Object.keys(config.widget_positions||{}).sort((a,b)=>((config.widget_positions[a]?.z||0)-(config.widget_positions[b]?.z||0))||a.localeCompare(b))}
function layoutFrameSignature(name){
  const p=config.widget_positions[name],s=config.widget_settings?.[name]||{};
  return [p.x??0.5,p.y??0.5,p.anchor??'nw',p.width??0.18,p.height??0.08,p.fixed_size??false,
    p.fit_scale_x??1,p.fit_scale_y??1,p.page??'default',s.font_scale??1,s.image_scale??0.45,s.style??''];
}
function previewWidgetRect(name){
  if(previewRects[name])return {...previewRects[name]};
  const position=config.widget_positions[name],snapshot=meta.widget_bounds;
  const frame=position.display_frame;
  if(frame&&!frame.glass_slot&&JSON.stringify(frame.signature)===JSON.stringify(layoutFrameSignature(name)))return {x:frame.x,y:frame.y,width:frame.width,height:frame.height};
  const measured=snapshot?.page===(config.active_page||'default')?snapshot.widgets?.[name]:null;
  if(measured&&measured.position.anchor===(position.anchor||'nw'))return {
    x:measured.x+(position.x||0)-measured.position.x,y:measured.y+(position.y||0)-measured.position.y,
    width:measured.width,height:measured.height
  };
  const anchor=position.anchor||'nw',width=position.width||0.18,height=position.height||0.08;
  const ax=['ne','e','se'].includes(anchor)?1:['nw','w','sw'].includes(anchor)?0:0.5;
  const ay=['sw','s','se'].includes(anchor)?1:['nw','n','ne'].includes(anchor)?0:0.5;
  return {x:(position.x||0)-ax*width,y:(position.y||0)-ay*height,width,height};
}
function selectPreviewPage(page){
  config.active_page=page;previewRects={};selectedNames.clear();renderPreviewWidgets();updateWorkspace();
}
function previewWidgetVisible(name){
  if((config.widget_positions[name].page||'default')!==(config.active_page||'default'))return false;
  const snapshot=meta.widget_bounds;
  if(meta.widget_pages&&meta.widget_pages[name]!==config.widget_positions[name].page)return true;
  return !snapshot||snapshot.page!==(config.active_page||'default')||!!snapshot.widgets?.[name];
}
function movePreviewWidget(name,x,y){
  const position=config.widget_positions[name],rect=previewWidgetRect(name);
  rect.x+=x-(position.x||0);rect.y+=y-(position.y||0);
  if(rect.x<0||rect.y<0||rect.x+rect.width>1||rect.y+rect.height>1)return false;
  for(const other of sortedWidgetNames()){
    if(other===name||!previewWidgetVisible(other))continue;
    const obstacle=previewWidgetRect(other);
    if(rect.x<obstacle.x+obstacle.width&&rect.x+rect.width>obstacle.x&&rect.y<obstacle.y+obstacle.height&&rect.y+rect.height>obstacle.y)return false;
  }
  position.x=x;position.y=y;if(previewRects[name])previewRects[name]=rect;setDirty();return true;
}
function positionPreviewElement(element,name){
  const rect=previewWidgetRect(name);
  element.style.left=`${rect.x*100}%`;element.style.top=`${rect.y*100}%`;
  element.style.width=`${rect.width*100}%`;element.style.height=`${rect.height*100}%`;
}
function rectFits(name,rect,others=null,excluded=new Set()){
  if(rect.x<-1e-8||rect.y<-1e-8||rect.x+rect.width>1+1e-8||rect.y+rect.height>1+1e-8)return false;
  for(const other of sortedWidgetNames()){
    if(other===name||excluded.has(other)||!previewWidgetVisible(other))continue;const obstacle=others?.[other]||previewWidgetRect(other);
    const gap=meta.widget_gap??6,gapX=gap/(meta.widget_bounds?.width||1000),gapY=gap/(meta.widget_bounds?.height||500);
    if(rect.x<obstacle.x+obstacle.width+gapX-1e-8&&rect.x+rect.width>obstacle.x-gapX+1e-8&&rect.y<obstacle.y+obstacle.height+gapY-1e-8&&rect.y+rect.height>obstacle.y-gapY+1e-8)return false;
  }return true;
}
function calendarResizeRect(name,start,width,height){
  const screen=meta.widget_bounds||{width:1000,height:500};
  width=Math.max(Math.min(140/screen.width,start.width),Math.min(1,width));
  height=Math.max(Math.min(100/screen.height,start.height),Math.min(1,height));
  const rectangle=amount=>({...start,width:start.width+(width-start.width)*amount,height:start.height+(height-start.height)*amount});
  let amount=1,blocked=!rectFits(name,rectangle(1));
  if(blocked){let low=0,high=1;for(let i=0;i<24;i++){const middle=(low+high)/2;if(rectFits(name,rectangle(middle)))low=middle;else high=middle}amount=low}
  return {rect:rectangle(amount),blocked};
}
function setCalendarPreviewHeight(name,percent){
  if(!Number.isFinite(percent)||config.widget_positions[name].locked)return;
  const before=layoutSnapshot(),start=previewWidgetRect(name),result=calendarResizeRect(name,start,start.width,Math.max(10,Math.min(100,percent))/100);
  freezePreviewLayout();applyPreviewRect(name,result.rect);recordLayout(before);setDirty();renderPreviewWidgets();
  setStatus(result.blocked?'Height stopped at another widget or the screen edge.':'Calendar height changed. Save when ready.',result.blocked);
}
function applyPreviewRect(name,rect){
  const position=config.widget_positions[name],measured=meta.widget_bounds?.widgets?.[name],old=previewWidgetRect(name);
  if(measured?.raw_width&&measured.position.anchor===(position.anchor||'nw')){
    position.x=measured.position.x+rect.x-measured.raw_x;position.y=measured.position.y+rect.y-measured.raw_y;
    position.fit_scale_x=rect.width/measured.raw_width;position.fit_scale_y=rect.height/measured.raw_height;
  }else{position.x+=(rect.x-old.x);position.y+=(rect.y-old.y)}
  for(const axis of ['x','y'])position[axis]=Math.max(0,Math.min(1,position[axis]));
  for(const axis of ['x','y'])if(position[`fit_scale_${axis}`]!==undefined)position[`fit_scale_${axis}`]=Math.max(.001,Math.min(4,position[`fit_scale_${axis}`]));
  position.display_frame={...rect,signature:layoutFrameSignature(name)};
  previewRects[name]={...rect};
}
function freezePreviewLayout(){for(const name of sortedWidgetNames())if(previewWidgetVisible(name))applyPreviewRect(name,previewWidgetRect(name))}
function showGuides(guides=[]){
  for(const node of Array.from(overlay.querySelectorAll('.alignment-guide')))node.remove();
  for(const guide of guides){const line=document.createElement('div');line.className='alignment-guide';line.style.position='absolute';line.style.pointerEvents='none';line.style.background='#f6b84c';line.style.zIndex='10000';
    if(guide.axis==='x'){line.style.left=`${guide.value*100}%`;line.style.top='0';line.style.width='1px';line.style.height='100%'}else{line.style.top=`${guide.value*100}%`;line.style.left='0';line.style.height='1px';line.style.width='100%'}overlay.appendChild(line)}
}
function guidedPreviewRect(name,rect,excluded=new Set([name])){
  const guides=[],viewport=overlay.getBoundingClientRect();rect={...rect};
  for(const axis of ['x','y']){const size=axis==='x'?'width':'height',targets=[0,0.5,1];
    for(const other of sortedWidgetNames())if(!excluded.has(other)&&previewWidgetVisible(other)){const r=previewWidgetRect(other);targets.push(r[axis],r[axis]+r[size]/2,r[axis]+r[size])}
    let nearest=null;for(const target of targets)for(const offset of [0,rect[size]/2,rect[size]]){const distance=target-rect[axis]-offset;if(!nearest||Math.abs(distance)<Math.abs(nearest.distance))nearest={distance,target}}
    if(nearest&&Math.abs(nearest.distance)<=6/Math.max(1,viewport[size])){rect[axis]+=nearest.distance;guides.push({axis,value:nearest.target})}
  }return {rect,guides};
}
function movableSelection(name,includeGroups=true){
  if(!selectedNames.has(name))selectedNames=new Set([name]);
  selectedNames=new Set([...selectedNames].filter(n=>config.widget_positions[n]&&!config.widget_positions[n].locked&&previewWidgetVisible(n)));
  if(includeGroups){
    const groups=new Set([...selectedNames].map(n=>(config.widget_positions[n].group||'').trim()).filter(Boolean));
    for(const n of sortedWidgetNames())if(previewWidgetVisible(n)&&!config.widget_positions[n].locked&&groups.has((config.widget_positions[n].group||'').trim()))selectedNames.add(n);
  }
  return Object.fromEntries([...selectedNames].map(n=>[n,{...previewWidgetRect(n)}]));
}
function movePreviewSelection(starts,dx,dy,{snap=false,clamp=false}={}){
  const names=Object.keys(starts),excluded=new Set(names);if(!names.length)return {blocked:false,guides:[]};
  const left=Math.min(...names.map(n=>starts[n].x)),top=Math.min(...names.map(n=>starts[n].y));
  const width=Math.max(...names.map(n=>starts[n].x+starts[n].width))-left,height=Math.max(...names.map(n=>starts[n].y+starts[n].height))-top;
  if(snap&&config.snap_to_grid){const grid=config.grid_size||0.01;dx=Math.round(dx/grid)*grid;dy=Math.round(dy/grid)*grid}
  let bounds={x:left+dx,y:top+dy,width,height},guides=[];
  if(clamp){bounds.x=Math.max(0,Math.min(1-width,bounds.x));bounds.y=Math.max(0,Math.min(1-height,bounds.y))}
  if(snap){const guided=guidedPreviewRect(names[0],bounds,excluded);bounds=guided.rect;guides=guided.guides}
  const rects=Object.fromEntries(names.map(n=>[n,{...starts[n],x:starts[n].x+bounds.x-left,y:starts[n].y+bounds.y-top}]));
  if(!names.every(n=>rectFits(n,rects[n],null,excluded)))return {blocked:true,guides:[]};
  if(names.some(n=>{const current=previewWidgetRect(n);return Math.abs(rects[n].x-current.x)>1e-8||Math.abs(rects[n].y-current.y)>1e-8})){
    freezePreviewLayout();for(const n of names)applyPreviewRect(n,rects[n]);setDirty();
  }
  return {blocked:false,guides};
}
function updatePreviewSelectionElements(blocked=false){
  for(const element of Array.from(overlay.children))if(element.dataset.name){const name=element.dataset.name;
    element.classList.toggle('active',selectedNames.has(name));element.classList.toggle('blocked',blocked&&selectedNames.has(name));
    element.setAttribute('aria-pressed',String(selectedNames.has(name)));positionPreviewElement(element,name);
  }
}
function arrangePreviewSelection(operation){
  if(busy||draggedEl)return;const names=sortedWidgetNames().filter(n=>selectedNames.has(n)&&previewWidgetVisible(n)&&!config.widget_positions[n].locked);
  const spacing=operation.startsWith('space'),horizontal=['left','center','right','space_x'].includes(operation),axis=horizontal?'x':'y',size=horizontal?'width':'height';
  if(names.length<(spacing?3:2)){setStatus(spacing?'Select at least three widgets to space them.':'Select at least two widgets to align them.',true);return}
  const rects=Object.fromEntries(sortedWidgetNames().filter(previewWidgetVisible).map(n=>[n,previewWidgetRect(n)]));names.sort((a,b)=>rects[a][axis]-rects[b][axis]);
  const low=Math.min(...names.map(n=>rects[n][axis])),high=Math.max(...names.map(n=>rects[n][axis]+rects[n][size]));
  const gap=(high-low-names.reduce((sum,n)=>sum+rects[n][size],0))/(names.length-1);let cursor=low;
  if(spacing&&gap<0){setStatus('There is not enough room to space these widgets.',true);return}
  for(const name of names){const r=rects[name];r[axis]=spacing?cursor:['left','top'].includes(operation)?low:['right','bottom'].includes(operation)?high-r[size]:(low+high-r[size])/2;cursor+=r[size]+gap}
  if(!names.every(n=>rectFits(n,rects[n],rects))){setStatus('That arrangement would overlap another widget or leave the screen.',true);return}
  const before=layoutSnapshot();freezePreviewLayout();for(const name of names)applyPreviewRect(name,rects[name]);recordLayout(before);setDirty();renderPreviewWidgets();setStatus('Selection arranged. Save when ready.');
}
function renderPreviewWidgets(){
  overlay.innerHTML='';updatePreviewMode();if(!config.widget_positions||streamInterval)return;
  const displayedPage=meta.active_page??meta.widget_bounds?.page??config.active_page??'default';
  const pendingPage=(config.active_page||'default')!==displayedPage;
  img.style.visibility=pendingPage?'hidden':'';
  document.getElementById('preview-hint').textContent=pendingPage?`Page ${config.active_page}: save changes to display this page.`:'Drag a widget to arrange your display. Save when you’re ready.';
  for(const name of sortedWidgetNames()){
    const position=config.widget_positions[name];if(!previewWidgetVisible(name))continue;
    const element=document.createElement('div');element.className='widget-box';element.classList.toggle('locked',!!position.locked);element.classList.toggle('active',selectedNames.has(name));element.setAttribute('aria-pressed',String(selectedNames.has(name)));
    const label=document.createElement('span');label.textContent=widgetLabel(name);element.appendChild(label);element.dataset.name=name;element.tabIndex=0;element.setAttribute('role','button');element.setAttribute('aria-label',`${humanizeKey(name)}${position.locked?', locked':', use arrow keys to move; Enter to edit'}`);
    positionPreviewElement(element,name);element.style.zIndex=String(position.z||0);
    element.onpointerdown=startDrag;element.onkeydown=event=>{
      if(busy)return;
      if(event.key==='Enter'||event.key===' '){event.preventDefault();selectedWidgetName=name;selectedNames=new Set([name]);switchTab('widgets');renderPreviewWidgets();document.getElementById('nav-widgets').focus();return}
      if(position.locked||!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key))return;
      event.preventDefault();const before=layoutSnapshot(),step=event.shiftKey?10:1,viewport=overlay.getBoundingClientRect();
      const dx=(event.key==='ArrowRight'?step:event.key==='ArrowLeft'?-step:0)/Math.max(1,viewport.width);
      const dy=(event.key==='ArrowDown'?step:event.key==='ArrowUp'?-step:0)/Math.max(1,viewport.height);
      const result=movePreviewSelection(movableSelection(name),dx,dy);updatePreviewSelectionElements(result.blocked);
      if(!result.blocked)recordLayout(before);else setStatus('Another widget or the screen edge is in the way.',true);
    };
    if(!position.locked&&meta.widget_bounds?.widgets?.[name]?.raw_width){const handle=document.createElement('button');handle.className='resize-handle';handle.textContent='↘';handle.setAttribute('aria-label',`Resize ${humanizeKey(name)}`);handle.onpointerdown=event=>{event.stopPropagation();startDrag({...event,button:event.button,currentTarget:element,clientX:event.clientX,clientY:event.clientY,pointerId:event.pointerId,preventDefault:()=>event.preventDefault(),resize:true})};element.appendChild(handle)}
    overlay.appendChild(element);
  }
}
function startDrag(event){
  if(busy||event.button!==0)return;const name=event.currentTarget.dataset.name,position=config.widget_positions[name];
  selectedWidgetName=name;
  if(position.locked){if(activeTab==='widgets')renderWidgetsTab();return}
  if(!event.resize&&(multiSelect||event.ctrlKey||event.metaKey)){if(selectedNames.has(name))selectedNames.delete(name);else selectedNames.add(name);updatePreviewSelectionElements();event.currentTarget.focus();event.preventDefault();return}
  if(event.resize)selectedNames=new Set([name]);const starts=movableSelection(name,!event.resize);
  draggedEl=event.currentTarget;updatePreviewSelectionElements();draggedEl.focus();
  const rect=overlay.getBoundingClientRect();dragState={pointerId:event.pointerId,startX:event.clientX,startY:event.clientY,x:position.x||0,y:position.y||0,width:rect.width,height:rect.height,resize:!!event.resize,startRect:previewWidgetRect(name),starts,before:layoutSnapshot(),wasDirty:dirty};
  draggedEl.setPointerCapture?.(event.pointerId);event.preventDefault();
}
function updateDrag(event){
  if(!draggedEl||event.pointerId!==dragState.pointerId||!dragState.width||!dragState.height)return;
  const name=draggedEl.dataset.name,start=dragState.startRect,dx=(event.clientX-dragState.startX)/dragState.width,dy=(event.clientY-dragState.startY)/dragState.height;
  if(dx===0&&dy===0&&JSON.stringify(layoutSnapshot())===JSON.stringify(dragState.before))return;
  let blocked=false,guides=[];
  if(dragState.resize){
    const ticker=config.widget_settings?.[name]?.style==='Ticker',w=start.width*dragState.width,h=start.height*dragState.height;
    const deltaX=event.clientX-dragState.startX,deltaY=event.clientY-dragState.startY;
    if(name.split('_')[0]==='ical'&&config.widget_settings?.[name]?.style==='Month Calendar'){
      const resized=calendarResizeRect(name,start,start.width+dx,start.height+dy);blocked=resized.blocked;
      freezePreviewLayout();applyPreviewRect(name,resized.rect);setDirty();
    }else{
    let ratio=Math.max(0.5,Math.min(3,1+(ticker?deltaY/h:(deltaX*w+deltaY*h)/(w*w+h*h))));
    const measured=meta.widget_bounds.widgets[name];
    if(!config.liquid_glass||ticker)ratio=Math.min(ratio,4*measured.raw_height/start.height,ticker?Infinity:4*measured.raw_width/start.width);
    const rectangle=r=>({...start,width:ticker?start.width:start.width*r,height:start.height*r});
    if(!rectFits(name,rectangle(ratio))){blocked=true;let low=1,high=ratio;for(let i=0;i<24;i++){const middle=(low+high)/2;if(rectFits(name,rectangle(middle)))low=middle;else high=middle}ratio=low}
    if(Math.abs(ratio-1)>1e-8||JSON.stringify(layoutSnapshot())!==JSON.stringify(dragState.before)){freezePreviewLayout();applyPreviewRect(name,rectangle(ratio));setDirty()}
    }
  }else{
    const result=movePreviewSelection(dragState.starts,dx,dy,{snap:true,clamp:true});blocked=result.blocked;guides=result.guides;
  }
  updatePreviewSelectionElements(blocked);document.getElementById('preview-hint').textContent=blocked?'Stopped at another widget or the screen edge.':'Release to keep the change · Esc to cancel';showGuides(guides);positionPreviewElement(draggedEl,name);
}
overlay.onpointerdown=event=>{if(event.target===overlay&&!draggedEl){selectedNames.clear();renderPreviewWidgets()}};
document.addEventListener('pointermove',updateDrag);
function endDrag(event){if(!draggedEl||event.pointerId!==dragState.pointerId)return;if(Number.isFinite(event.clientX))updateDrag(event);const name=draggedEl.dataset.name;recordLayout(dragState.before);draggedEl=null;dragState=null;if(activeTab==='widgets')renderWidgetsTab();renderPreviewWidgets();Array.from(overlay.children).find(element=>element.dataset.name===name)?.focus();document.getElementById('preview-hint').textContent='Ctrl+click to select several · Drag selection together · Corner to resize'}
function cancelDrag(){if(!draggedEl)return;const before=dragState.before,wasDirty=dragState.wasDirty;draggedEl=null;dragState=null;restoreLayout(before);setDirty(wasDirty);document.getElementById('preview-hint').textContent='Change canceled.'}
document.addEventListener('pointerup',endDrag);document.addEventListener('pointercancel',cancelDrag);
function createTabIntro(tab,title,description){const intro=document.createElement('div');intro.className='tab-intro';const heading=document.createElement('h1');heading.textContent=title;const detail=document.createElement('p');detail.textContent=description;intro.appendChild(heading);intro.appendChild(detail);tab.appendChild(intro)}
function createDisclosure(title){const section=document.createElement('details');section.className='section disclosure';const summary=document.createElement('summary');summary.textContent=title;section.appendChild(summary);const body=document.createElement('div');body.className='section-body';section.appendChild(body);return body}
function createSection(title){const section=document.createElement('div');section.className='section';const heading=document.createElement('h2');heading.textContent=title;section.appendChild(heading);return section}
function addField(container,label,builder){
  const group=document.createElement('div');group.className='form-group';const caption=document.createElement('label');caption.textContent=label;
  const editor=builder(),control=editor.matches('input,select,textarea')?editor:editor.querySelector('input,select,textarea');
  if(control){control.id=control.id||`field-${++fieldId}`;caption.htmlFor=control.id;control.dataset.validationKey=`${activeTab}:${activeTab==='widgets'?selectedWidgetName:''}:${label}`;if(control.type==='number'&&invalidDrafts.has(control.dataset.validationKey)){control.value=invalidDrafts.get(control.dataset.validationKey);control.setAttribute('aria-invalid','true')}}
  group.appendChild(caption);group.appendChild(editor);container.appendChild(group);
}
function buildSelect(options,value,onChange,allowBlank=false,trackDirty=true){
  const select=document.createElement('select');if(allowBlank){const blank=document.createElement('option');blank.value='';blank.textContent='Choose…';select.appendChild(blank)}
  const normalized=(options||[]).map(option=>typeof option==='object'?option:{value:option,label:option});
  if(value!==undefined&&value!==null&&value!==''&&!normalized.some(option=>String(option.value)===String(value)))normalized.unshift({value,label:value});
  normalized.forEach(data=>{const option=document.createElement('option');option.value=data.value;option.textContent=data.label;if(String(data.value)===String(value))option.selected=true;select.appendChild(option)});
  select.onchange=event=>{onChange(event);if(trackDirty)setDirty()};return select;
}
function buildInput(type,value,onChange,attributes={}){
  const input=document.createElement('input');input.type=value==='__CONFIGURED__'?'password':type;
  if(type==='checkbox')input.checked=!!value;else input.value=value??'';
  if(value==='__CONFIGURED__'){input.title='Configured. Enter a new value to replace it.';input.autocomplete='new-password'}
  if(type==='number')input.step='any';Object.assign(input,attributes);
  input.oninput=event=>{const key=input.dataset.validationKey||input.id;if(type==='number'&&(input.value===''||!input.checkValidity())){invalidDrafts.set(key,input.value);input.setAttribute('aria-invalid','true');setDirty();setStatus('Enter a valid number before saving.',true);return}invalidDrafts.delete(key);input.removeAttribute('aria-invalid');onChange(event);setDirty()};return input;
}
function createGenericValueEditor(value,onChange,options={}){
  const nestedArray=Array.isArray(value)&&value.some(item=>item!==null&&typeof item==='object');
  if((typeof value==='object'&&value!==null&&!Array.isArray(value))||options.forceJson||nestedArray){
    const wrap=document.createElement('div'),input=document.createElement('textarea'),error=document.createElement('div');
    const key=options.key||`json-${++fieldId}`;input.value=invalidDrafts.get(key)??JSON.stringify(value??[],null,2);input.spellcheck=false;
    error.className='field-error';error.id=`error-${++fieldId}`;input.setAttribute('aria-describedby',error.id);
    const validate=()=>{try{const parsed=JSON.parse(input.value);onChange(parsed);invalidDrafts.delete(key);input.removeAttribute('aria-invalid');error.textContent=''}catch(_){invalidDrafts.set(key,input.value);input.setAttribute('aria-invalid','true');error.textContent='Enter valid JSON. Your edits will be kept until this is corrected.'}};
    input.oninput=()=>{validate();setDirty()};if(invalidDrafts.has(key)){input.setAttribute('aria-invalid','true');error.textContent='Enter valid JSON. Your edits will be kept until this is corrected.'}
    wrap.appendChild(input);wrap.appendChild(error);return wrap;
  }
  if(Array.isArray(value)){const input=document.createElement('textarea');input.value=value.join(', ');input.oninput=event=>{onChange(event.target.value.split(',').map(v=>v.trim()).filter(Boolean));setDirty()};return input}
  if(typeof value==='boolean')return buildInput('checkbox',value,event=>onChange(event.target.checked));
  if(typeof value==='number')return buildInput('number',value,event=>onChange(Number(event.target.value)));
  return buildInput('text',value??'',event=>onChange(event.target.value));
}
function createCalendarEditor(settings,widgetName){
  const editor=document.createElement('div'),feeds=Array.isArray(settings.feeds)?settings.feeds:(settings.urls||[]).map((url,index)=>typeof url==='object'?{...url}:{url,name:'',color:'',_source_index:index});
  const useFeeds=Array.isArray(settings.feeds)||(!settings.urls&&widgetName.split('_')[0]==='ical');
  const commit=()=>{if(useFeeds)settings.feeds=feeds;else settings.urls=feeds.map(feed=>({url:feed.url,_source_index:feed._source_index}));setDirty()};
  const help=document.createElement('p');help.className='helper-text';help.textContent='Add a calendar link, then test it before saving. A configured private link stays hidden. Leave this list empty to reuse your iCal calendars in Agenda or Commute.';editor.appendChild(help);
  feeds.forEach((feed,index)=>{
    const row=document.createElement('div');row.className='league-row';
    if(useFeeds){addField(row,'Calendar name',()=>buildInput('text',feed.name||'',e=>{feed.name=e.target.value;commit()}));addField(row,'Calendar color',()=>{const input=buildInput('color',feed.color||'#7dd3fc',e=>{feed.color=e.target.value;commit()});return input})}
    addField(row,'Calendar URL',()=>buildInput('text',feed.url||'',e=>{feed.url=e.target.value;commit()},{placeholder:'https://…/calendar.ics'}));
    const remove=document.createElement('button');remove.className='danger';remove.textContent='Remove calendar';remove.onclick=()=>{feeds.splice(index,1);commit();renderWidgetsTab()};row.appendChild(remove);editor.appendChild(row);
  });
  const add=document.createElement('button');add.className='secondary';add.textContent='Add calendar';add.onclick=()=>{feeds.push({name:'',url:'',color:'#7dd3fc'});commit();renderWidgetsTab()};editor.appendChild(add);
  const test=document.createElement('button');test.className='secondary';test.textContent='Test calendar';const result=document.createElement('p');result.className='helper-text';result.style.whiteSpace='pre-line';result.setAttribute('role','status');
  test.onclick=async()=>{test.disabled=true;result.textContent='Checking calendars…';try{const data=await fetchJson('/api/calendar-preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({widget_name:widgetName,config})});result.textContent=[data.timezone,...(data.events.length?data.events:['No events in the next 30 days.']),data.warning].filter(Boolean).join('\n')}catch(error){result.textContent=`Could not test calendar: ${error.message}`}finally{test.disabled=false}};editor.appendChild(test);editor.appendChild(result);return editor;
}
function createSportsEditor(settings,widgetName){
  const editor=document.createElement('div');editor.className='sports-editor';
  const help=document.createElement('p');help.className='helper-text';help.textContent='Choose the leagues you follow. Leave teams blank for every team, or enter abbreviations separated by commas (for example, CHI, GB).';editor.appendChild(help);
  const configs=Array.isArray(settings.configs)?settings.configs:[];
  if(!configs.length){const empty=document.createElement('p');empty.className='empty-state';empty.textContent='No leagues selected. Add a league to show scores on your display.';editor.appendChild(empty)}
  configs.forEach((entry,index)=>{
    const row=document.createElement('div');row.className='league-row';
    if(!entry||typeof entry!=='object'||Array.isArray(entry)){
      const warning=document.createElement('p');warning.className='field-error';warning.textContent='This saved league is invalid. Remove it and add a league below.';row.appendChild(warning);
    }else{
      const fields=document.createElement('div');fields.className='league-fields';
      addField(fields,'League',()=>buildSelect(SPORTS_LEAGUES,entry.league||'',event=>{entry.league=event.target.value},true));
      addField(fields,'Teams (optional)',()=>{const teams=Array.isArray(entry.teams)?entry.teams.join(', '):String(entry.teams||'');const input=buildInput('text',teams,event=>{entry.teams=Array.from(new Set(event.target.value.split(/[\s,;]+/).map(v=>v.trim().toUpperCase()).filter(Boolean)))});input.placeholder='All teams';input.autocomplete='off';return input});row.appendChild(fields);
    }
    const actions=document.createElement('div');actions.className='inline-row';const remove=document.createElement('button');remove.className='danger';remove.textContent='Remove league';remove.setAttribute('aria-label',`Remove league ${index+1}`);
    remove.onclick=()=>{settings.configs=configs.filter((_,i)=>i!==index);setDirty();renderWidgetsTab()};actions.appendChild(remove);row.appendChild(actions);editor.appendChild(row);
  });
  const add=document.createElement('button');add.className='secondary';add.textContent='Add league';add.onclick=()=>{const unused=SPORTS_LEAGUES.find(league=>!configs.some(entry=>entry?.league===league.value));settings.configs=[...configs,{league:unused?.value||'nfl',teams:[]}];setDirty();renderWidgetsTab()};editor.appendChild(add);return editor;
}
function renderGeneralTab(){/*__GENERAL__*/}
function renderAppearanceTab(){/*__APPEARANCE__*/}
function renderWidgetsTab(){/*__WIDGETS__*/}
function renderRemoteAudioTab(){/*__REMOTE_AUDIO__*/}
function renderDiagnosticsTab(){/*__DIAGNOSTICS__*/}
function renderActiveTab(){if(activeTab==='general')renderGeneralTab();else if(activeTab==='appearance')renderAppearanceTab();else if(activeTab==='widgets')renderWidgetsTab();else if(activeTab==='remote-audio')renderRemoteAudioTab();else renderDiagnosticsTab()}
function renderAll(){renderActiveTab();renderPreviewWidgets();updateWorkspace()}
img.onload=()=>{document.getElementById('preview-error').hidden=true;document.getElementById('preview-pane').style.aspectRatio=`${img.naturalWidth}/${img.naturalHeight}`;resizeOverlay()};
img.onerror=()=>{document.getElementById('preview-error').hidden=false;overlay.innerHTML=''};
window.addEventListener('resize',resizeOverlay);
window.addEventListener('beforeunload',event=>{if(dirty){event.preventDefault();event.returnValue=''}});
document.querySelector('.tabs').addEventListener('keydown',event=>{
  if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(event.key)||busy)return;
  const tabs=Array.from(document.querySelectorAll('.tab-btn')),current=tabs.findIndex(tab=>tab.dataset.tab===activeTab);
  const index=event.key==='Home'?0:event.key==='End'?tabs.length-1:(current+(['ArrowRight','ArrowDown'].includes(event.key)?1:-1)+tabs.length)%tabs.length;
  event.preventDefault();switchTab(tabs[index].dataset.tab);tabs[index].focus();
});
document.addEventListener('keydown',event=>{
  if(event.key==='Escape'){cancelDrag();closeFullscreen()}
  if(event.key==='Tab'&&!document.getElementById('fullscreen-modal').hidden){event.preventDefault();document.getElementById('fullscreen-close').focus()}
  if((event.ctrlKey||event.metaKey)&&!event.target.matches('input,textarea,select')){if(event.key.toLowerCase()==='z'){event.preventDefault();event.shiftKey?redoLayout():undoLayout()}if(event.key.toLowerCase()==='y'){event.preventDefault();redoLayout()}}
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='s'){event.preventDefault();saveConfig()}
});
setInterval(()=>{if(!document.hidden&&!draggedEl&&!streamInterval&&!fullscreenInterval)refreshPreview()},10000);
loadState();
</script></body></html>
"""


def _profiles_dir():
    return os.path.join(os.path.dirname(os.path.abspath("config.json")), "profiles")


def _list_profiles():
    os.makedirs(_profiles_dir(), exist_ok=True)
    return sorted(os.path.splitext(name)[0] for name in os.listdir(_profiles_dir()) if name.lower().endswith(".json"))


def _redact_config(config):
    safe = json.loads(json.dumps(config))
    for key in list(safe):
        if key.lower() in SENSITIVE_KEYS and safe.get(key):
            safe[key] = REDACTED_VALUE

    for widget_name, settings in safe.get("widget_settings", {}).items():
        if not isinstance(settings, dict):
            continue
        for key in list(settings):
            if key.lower() in SENSITIVE_KEYS and settings.get(key):
                settings[key] = REDACTED_VALUE

        widget_type = widget_name.split("_", 1)[0]
        if widget_type in {"ical", "dailyagenda", "commute"}:
            for index, feed in enumerate(settings.get("feeds", [])):
                if isinstance(feed, dict) and feed.get("url"):
                    feed["url"] = REDACTED_VALUE
                    feed["_source_index"] = index
        if widget_type in {"ical", "commute", "dailyagenda"} and isinstance(settings.get("urls"), list):
            settings["urls"] = [REDACTED_VALUE if url else url for url in settings["urls"]]
    return safe


def _restore_redacted_values(incoming, current):
    if incoming == REDACTED_VALUE:
        if current is None:
            raise ValueError("The saved calendar changed. Reload settings and try again.")
        return json.loads(json.dumps(current))
    if isinstance(incoming, dict):
        current_dict = current if isinstance(current, dict) else {}
        return {
            key: _restore_redacted_values(value, current_dict.get(key))
            for key, value in incoming.items() if key != "_source_index"
        }
    if isinstance(incoming, list):
        current_list = current if isinstance(current, list) else []
        restored = []
        for index, value in enumerate(incoming):
            source = value.get("_source_index", index) if isinstance(value, dict) else index
            old = current_list[source] if isinstance(source, int) and 0 <= source < len(current_list) else None
            if isinstance(value, dict) and "url" in value and isinstance(old, str):
                # Agenda/Commute URL rows retain their source identity while editing.
                restored.append(_restore_redacted_values(value["url"], old))
            elif isinstance(value, dict) and set(value) <= {"url", "_source_index"}:
                restored.append(_restore_redacted_values(value["url"], old))
            else:
                restored.append(_restore_redacted_values(value, old))
        return restored
    return incoming


def _safe_copy_config(app):
    return _redact_config(app.config)


def _client_is_loopback(client_address):
    host = client_address[0] if client_address else ""
    return host in {"127.0.0.1", "::1", "localhost"}


def _build_diagnostics(app):
    lines = [
        f"Background Mode: {app.config.get('background_mode', 'Camera')}",
        f"Render FPS: {app.config.get('camera_fps', 30)}",
        f"Source FPS: {getattr(app, 'source_fps', 0.0):.1f}",
        f"Low Power Mode: {'ON' if app.config.get('low_power_mode') else 'OFF'}",
        f"Render Path: {getattr(app, 'media_backend_name', 'none').upper()}",
        f"Active Page: {app.config.get('active_page', 'default')}",
        f"Current Scene: {getattr(app, 'current_scene_name', '') or 'none'}",
        f"Scene Scheduler: {'ON' if app.config.get('scene_schedule_enabled') else 'OFF'}",
        "",
        "Per-widget diagnostics:",
    ]
    for name in app.get_sorted_widget_names():
        widget = app.widget_manager.widgets.get(name)
        layout = app.get_widget_layout(name)
        last_updated = getattr(widget, "last_updated", None)
        refresh_text = last_updated.strftime("%Y-%m-%d %H:%M:%S") if last_updated else "never"
        failure_count = getattr(widget, "refresh_failures", 0) if widget else 0
        last_error = getattr(widget, "last_error", "") if widget else ""
        visible = "yes" if app.widget_is_visible(name) else "no"
        lines.append(f"{name}: page={layout.get('page')} z={layout.get('z')} visible={visible} locked={layout.get('locked')} last_refresh={refresh_text} failures={failure_count} error={last_error or 'none'}")
    return lines


def _build_state(app):
    config = _safe_copy_config(app)
    return {
        "config": config,
        "meta": {
            "version": APP_VERSION,
            "release_notes": RELEASE_NOTES,
            "config_backups": app.list_config_backups() if hasattr(app, "list_config_backups") else [],
            "recovery_notice": getattr(app, "recovery_notice", ""),
            "timezones": pytz.common_timezones,
            "available_fonts": sorted(QFontDatabase.families()),
            "widget_types": [w for w in sorted(WIDGET_CLASSES.keys()) if w not in {"sunrise"}],
            "widget_registry": app.get_widget_registry_summary() if hasattr(app, "get_widget_registry_summary") else {},
            "templates": app.get_available_template_names(),
            "profiles": _list_profiles(),
            "current_profile": config.get("active_profile_name", "default"),
            "current_scene": getattr(app, "current_scene_name", ""),
            "layout_pages": app.get_layout_pages(),
            "active_page": config.get("active_page", "default"),
            "widget_pages": {name: layout.get("page", "default") for name, layout in config.get("widget_positions", {}).items()},
            "widget_bounds": getattr(app, "preview_widget_bounds", {}),
            "widget_gap": WIDGET_GAP,
            "radar_sources": [{"value": key, "label": info["label"]} for key, info in RADAR_SOURCES.items()],
            "remote_audio_receivers": RECEIVERS,
            "widget_statuses": {name: app.get_widget_status(name) for name in config.get("widget_positions", {})},
            "remote_audio_status": app.remote_audio_manager.status() if hasattr(app, "remote_audio_manager") else {},
            "diagnostics_lines": _build_diagnostics(app),
            "background_mode_options": ["None"] + [f"Camera {i}" for i in app.detect_available_cameras()] + ["Camera", "Image", "Video", "YouTube"],
            "background_status": getattr(app, "background_status", ""),
            "youtube_quality_options": ["Best Available", "1080p", "720p", "480p"],
            "feed_refresh_options": [
                {"value": "900000", "label": "15 minutes"},
                {"value": "1800000", "label": "30 minutes"},
                {"value": "3600000", "label": "1 hour"},
                {"value": "7200000", "label": "2 hours"},
                {"value": "21600000", "label": "6 hours"},
                {"value": "43200000", "label": "12 hours"},
                {"value": "86400000", "label": "24 hours"},
            ],
        },
    }


def _save_profile(app, name):
    safe = "".join(ch for ch in (name or "default").strip() if ch.isalnum() or ch in ("-", "_")).strip() or "default"
    os.makedirs(_profiles_dir(), exist_ok=True)
    with open(os.path.join(_profiles_dir(), f"{safe}.json"), "w", encoding="utf-8") as f:
        app.migrate_config_schema()
        app.config["active_profile_name"] = safe
        json.dump(app.config, f, indent=2)
    app.save_config()
    return f"Saved profile: {safe}"


def _load_profile(app, name):
    safe = "".join(ch for ch in (name or "").strip() if ch.isalnum() or ch in ("-", "_")).strip()
    if not safe:
        raise ValueError("Profile name is required")
    path = os.path.join(_profiles_dir(), f"{safe}.json")
    if not os.path.exists(path):
        raise FileNotFoundError(f"Profile not found: {safe}")
    with open(path, "r", encoding="utf-8") as f:
        loaded = json.load(f)
    app.config.clear()
    app.config.update(loaded)
    app.migrate_config_schema()
    app.handle_remote_config_update()
    return f"Loaded profile: {safe}"


def _handle_action(app, action, payload):
    if action == "restore_backup_file":
        return app.restore_config_data(payload.get("config"), os.path.basename(str(payload.get("name") or "selected backup")))
    if action == "restore_backup":
        return app.restore_config_backup(payload.get("name", ""))
    if action == "readable_pages":
        return app.spread_readable_pages()
    if action == "undo_layout":
        app.undo_layout_change()
        return "Layout change undone."
    if action == "refresh_widget":
        return app.refresh_widget(payload.get("widget_name", ""))
    if action == "save_profile":
        return _save_profile(app, payload.get("name"))
    if action == "load_profile":
        return _load_profile(app, payload.get("name"))
    if action == "apply_template":
        app.apply_template((payload.get("name") or "").strip())
        return f"Applied template: {(payload.get('name') or '').strip()}"
    if action == "save_template":
        safe = app.save_current_as_template((payload.get("name") or "").strip())
        app.save_config()
        return f"Saved template: {safe}"
    if action == "remove_template":
        name = (payload.get("name") or "").strip()
        if not app.remove_saved_template(name):
            raise ValueError(f"Could not remove template: {name}")
        return f"Removed template: {name}"
    if action == "add_widget":
        widget_type = (payload.get("widget_type") or "").strip()
        if not widget_type:
            raise ValueError("Widget type is required")
        name = app.add_widget_by_type(widget_type)
        return f"Added widget: {name}"
    if action == "remove_widget":
        widget_name = (payload.get("widget_name") or "").strip()
        if not app.remove_widget_by_name(widget_name, confirm=False):
            raise ValueError(f"Could not remove widget: {widget_name}")
        return f"Removed widget: {widget_name}"
    if action == "rename_widget":
        old_name = (payload.get("old_name") or "").strip()
        new_name = (payload.get("new_name") or "").strip()
        if not old_name or not new_name:
            raise ValueError("Both old_name and new_name are required")
        if new_name in app.config.get("widget_positions", {}):
            raise ValueError("New widget name already exists")
        app.config["widget_positions"][new_name] = app.config["widget_positions"].pop(old_name)
        app.config["widget_settings"][new_name] = app.config["widget_settings"].pop(old_name)
        app.widget_manager.load_widgets()
        app.central_widget.update()
        app.save_config()
        return f"Renamed widget: {old_name} -> {new_name}"
    raise ValueError(f"Unknown action: {action}")


class MagicMirrorHandler(BaseHTTPRequestHandler):
    def _configured_token(self):
        return (self.server.app.config.get("web_server_token") or "").strip()

    def _request_token(self, parsed):
        auth_header = self.headers.get("Authorization", "")
        if auth_header.lower().startswith("bearer "):
            return auth_header[7:].strip()
        query_token = (parse_qs(parsed.query).get("token") or [""])[0].strip()
        if query_token:
            return query_token
        raw_cookie = self.headers.get("Cookie", "")
        if raw_cookie:
            cookie = SimpleCookie()
            cookie.load(raw_cookie)
            if "magicmirror_token" in cookie:
                return cookie["magicmirror_token"].value.strip()
        return ""

    def _is_authorized(self, parsed):
        token = self._configured_token()
        if not token or _client_is_loopback(self.client_address):
            return True
        request_token = self._request_token(parsed)
        return bool(request_token) and secrets.compare_digest(request_token, token)

    def _send_security_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'",
        )

    def _origin_is_allowed(self):
        origin = self.headers.get("Origin", "").strip()
        if not origin:
            return True
        host = self.headers.get("Host", "").strip().lower()
        return urlparse(origin).netloc.lower() == host

    def _send_json(self, status, payload):
        self.send_response(status)
        self.send_header("Content-type", "application/json")
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode("utf-8"))

    def _read_json_payload(self):
        length = int(self.headers.get("Content-Length", 0))
        if length > 1024 * 1024:
            raise ValueError("Request body is too large")
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw)

    def do_GET(self):
        parsed = urlparse(self.path)
        if not self._is_authorized(parsed):
            self.send_error(401, "Unauthorized")
            return
        if parsed.path == "/":
            query_token = (parse_qs(parsed.query).get("token") or [""])[0].strip()
            configured_token = self._configured_token()
            if query_token and configured_token and secrets.compare_digest(query_token, configured_token):
                self.send_response(303)
                self.send_header("Location", "/")
                self.send_header(
                    "Set-Cookie",
                    f"magicmirror_token={query_token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=2592000",
                )
                self._send_security_headers()
                self.end_headers()
                return
            html = HTML_TEMPLATE.replace("__THEME_PRESETS__", json.dumps(THEME_PRESETS)).replace("__ACCESSIBILITY_PRESETS__", json.dumps(ACCESSIBILITY_PRESETS))
            html = html.replace("__STUDIO_CSS__", WEB_CSS)
            html = html.replace("/*__GENERAL__*/", self.server.general_js)
            html = html.replace("/*__APPEARANCE__*/", self.server.appearance_js)
            html = html.replace("/*__WIDGETS__*/", self.server.widgets_js)
            html = html.replace("/*__REMOTE_AUDIO__*/", self.server.remote_audio_js)
            html = html.replace("/*__DIAGNOSTICS__*/", self.server.diagnostics_js)
            self.send_response(200)
            self.send_header("Content-type", "text/html")
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(html.encode("utf-8"))
            return
        if parsed.path == "/api/state":
            self._send_json(200, _build_state(self.server.app))
            return
        if parsed.path == "/api/preview":
            self.handle_preview()
            return
        self.send_error(404)

    def do_POST(self):
        parsed = urlparse(self.path)
        if not self._is_authorized(parsed):
            self.send_error(401, "Unauthorized")
            return
        if not self._origin_is_allowed():
            self.send_error(403, "Origin not allowed")
            return
        try:
            payload = self._read_json_payload()
        except Exception as e:
            self.send_error(400, str(e))
            return
        if parsed.path == "/api/backup/export":
            try:
                # A complete backup includes credentials; only this explicit, authenticated
                # same-origin action returns them. Ordinary state remains redacted.
                candidate = self.server.app.call_on_ui_thread(
                    lambda: self.server.app.validate_config_backup(_restore_redacted_values(payload.get("config", {}), self.server.app.config)))
                self._send_json(200, {"filename": self.server.app.backup_filename(), "config": candidate})
            except Exception:
                self._send_json(400, {"error": "Could not create a backup. Check the current settings."})
            return
        if parsed.path == "/api/backup/validate":
            try:
                candidate = self.server.app.validate_config_backup(payload.get("config"))
                self._send_json(200, {"widget_count": len(candidate["widget_positions"])})
            except Exception:
                self._send_json(400, {"error": "Choose a valid MagicMirror settings backup (.json)"})
            return
        if parsed.path == "/api/calendar-preview":
            try:
                draft = self.server.app.call_on_ui_thread(lambda: _restore_redacted_values(payload.get("config", {}), self.server.app.config))
                validated = self.server.app.normalized_config(draft)
                result = preview_calendar(validated, payload.get("widget_name", ""))
                self._send_json(200, result)
            except Exception:
                self._send_json(400, {"error": "Check the calendar URL and timezone, then try again."})
            return
        if parsed.path == "/api/config":
            try:
                restored = _restore_redacted_values(payload, self.server.app.config)
                validated = self.server.app.normalized_config(restored)
                self.server.app.call_on_ui_thread(lambda: self.server.app.replace_remote_config(validated), timeout=15)
                self._send_json(200, {"status": "ok"})
            except Exception as e:
                self.send_error(500, str(e))
            return
        if parsed.path == "/api/action":
            try:
                message = self.server.app.call_on_ui_thread(
                    lambda: _handle_action(self.server.app, payload.get("action", ""), payload.get("payload", {})),
                    timeout=20,
                )
                self._send_json(200, {"status": "ok", "message": message})
            except Exception as e:
                self.send_error(500, str(e))
            return
        self.send_error(404)

    def handle_preview(self):
        img_bytes = self.server.app.call_on_ui_thread(
            self.server.app.capture_preview_image,
            timeout=5,
        )
        if img_bytes:
            self.send_response(200)
            self.send_header("Content-type", "image/jpeg")
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(img_bytes)
        else:
            self.send_error(503, "Preview not available")

    def log_message(self, format, *args):
        pass


class MagicMirrorServer(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, server_address, request_handler_class, app):
        super().__init__(server_address, request_handler_class)
        self.app = app
        self.general_js = GENERAL_JS
        self.appearance_js = APPEARANCE_JS
        self.widgets_js = WIDGETS_JS
        self.remote_audio_js = REMOTE_AUDIO_JS
        self.diagnostics_js = DIAGNOSTICS_JS


def start_server(app, host="127.0.0.1", port=815):
    server = MagicMirrorServer((host, port), MagicMirrorHandler, app)
    thread = threading.Thread(target=server.serve_forever)
    thread.daemon = True
    thread.start()
    return server

