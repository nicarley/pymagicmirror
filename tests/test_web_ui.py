"""Behavioral regression checks for the embedded manager's JavaScript."""
import ast
import json
from pathlib import Path
import shutil
import subprocess
import unittest


DOM = r"""
const assert=require('node:assert/strict');
class Element {
  constructor(tag='div'){this.tagName=tag.toUpperCase();this.children=[];this.style={};this.dataset={};this.attributes={};this.value='';this.id='';this.classList={toggle(){},add(){},remove(){}};this.clientWidth=1000;this.clientHeight=500}
  appendChild(child){child.parentElement=this;this.children.push(child);return child}
  set innerHTML(value){this.children=[]}
  setAttribute(key,value){this.attributes[key]=value}
  removeAttribute(key){delete this.attributes[key]}
  matches(selector){return selector.split(',').includes(this.tagName.toLowerCase())}
  querySelector(selector){return this.querySelectorAll(selector)[0]||null}
  querySelectorAll(selector){return this.children.flatMap(child=>[...(child.matches(selector)?[child]:[]),...child.querySelectorAll(selector)])}
  getBoundingClientRect(){return {left:0,top:0,width:this.clientWidth,height:this.clientHeight}}
  checkValidity(){return Number.isFinite(Number(this.value))}
  focus(){}
  setPointerCapture(){}
}
const nodes=new Map(),listeners={};
const document={
  getElementById(id){if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id)},
  createElement(tag){return new Element(tag)},
  querySelector(selector){return this.getElementById(selector)},
  querySelectorAll(){return []},
  addEventListener(name,callback){listeners[name]=callback}
};
"""


@unittest.skipUnless(shutil.which("node"), "Node.js is needed to check browser JavaScript")
class WebUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path(__file__).resolve().parents[1] / "web_server.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        values = {
            node.targets[0].id: ast.literal_eval(node.value)
            for node in tree.body
            if isinstance(node, ast.Assign)
            and isinstance(node.targets[0], ast.Name)
            and isinstance(node.value, (ast.Constant, ast.Dict, ast.List))
        }
        html = values["HTML_TEMPLATE"]
        for name in ("THEME_PRESETS", "ACCESSIBILITY_PRESETS"):
            html = html.replace(f"__{name}__", json.dumps(values[name]))
        for name in ("GENERAL", "APPEARANCE", "WIDGETS", "REMOTE_AUDIO", "DIAGNOSTICS"):
            html = html.replace(f"/*__{name}__*/", values[f"{name}_JS"])
        cls.script = html.split("<script>", 1)[1].split("</script>", 1)[0]

    def run_js(self, assertions):
        # Avoid automatic page initialization; exercise the same page functions.
        script = DOM + self.script.split("img.onload=", 1)[0]
        result = subprocess.run(
            [shutil.which("node"), "-"],
            input=script + "\n(async()=>{\n" + assertions + "\n})().catch(error=>{console.error(error);process.exitCode=1});",
            capture_output=True, text=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_preview_modes_do_not_modify_layout_or_dirty_state(self):
        self.run_js(r"""
          state={};config={active_page:'default',widget_positions:{a:{page:'default',x:.1,y:.2}}};
          meta={active_page:'default'};const original=JSON.stringify(config);
          renderPreviewWidgets();assert.equal(overlay.hidden,true);
          setPreviewEditing(true);assert.equal(overlay.hidden,false);
          assert.equal(document.getElementById('mode-edit').attributes['aria-pressed'],'true');
          setPreviewEditing(false);assert.equal(overlay.hidden,true);
          assert.equal(dirty,false);assert.equal(JSON.stringify(config),original);
          setDirty();setPreviewEditing(true);assert.equal(dirty,true);
          streamInterval=1;updatePreviewMode();assert.equal(overlay.hidden,true);
          streamInterval=null;updatePreviewMode();assert.equal(overlay.hidden,false);
        """)

    def test_page_picker_tracks_draft_page_and_widget_count(self):
        self.run_js(r"""
          state={};config={active_page:'default',widget_positions:{a:{page:'default'},b:{page:'evening'}}};
          meta={active_page:'default',layout_pages:['default','evening']};
          updateWorkspace();assert.equal(document.getElementById('preview-page').value,'default');
          selectPreviewPage('evening');assert.equal(document.getElementById('preview-page').value,'evening');
          assert.match(document.getElementById('display-summary').textContent,/1 widget.*Evening/);
          assert.match(document.getElementById('workspace-hint').textContent,/Save changes/);
          setBusy(true);assert.equal(document.getElementById('preview-page').disabled,true);
          setBusy(false);assert.equal(document.getElementById('preview-page').disabled,false);
        """)

    def test_content_editor_keeps_actions_and_disclosures_available(self):
        self.run_js(r"""
          state={};config={widget_positions:{weatherforecast_1:{page:'default'}},widget_settings:{weatherforecast_1:{days:5}}};
          meta={widget_types:['weatherforecast'],widget_registry:{weatherforecast:{display_name:'Weather forecast'}},layout_pages:['default']};
          renderWidgetsTab();const tab=document.getElementById('tab-widgets');
          const disclosures=tab.children.filter(child=>child.tagName==='DETAILS');
          assert.equal(disclosures.length,2);
          assert.equal(disclosures[0].children[0].textContent,'Alignment tools');
          assert.equal(disclosures[1].children[0].textContent,'Templates');
          assert.equal(tab.querySelectorAll('button').some(button=>button.textContent==='Refresh now'),true);
          assert.equal(tab.querySelectorAll('button').some(button=>button.textContent==='Remove'),true);
          assert.equal(widgetLabel('weatherforecast_1'),'Weather forecast 1');
          assert.equal(widgetLabel('custom_name'),'Custom Name');
        """)

    def test_full_page_javascript_parses(self):
        result = subprocess.run(
            [shutil.which("node"), "--check", "-"], input=self.script,
            capture_output=True, text=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_radar_selector_supports_old_settings_and_saves_source(self):
        self.run_js(r"""
          state={};config={widget_positions:{weatherradar_1:{x:.1,y:.1,page:'default'}},widget_settings:{weatherradar_1:{image_scale:.45,refresh_minutes:5}}};
          selectedWidgetName='weatherradar_1';
          meta={widget_types:['weatherradar'],layout_pages:['default'],radar_sources:[{value:'national',label:'National radar (CONUS)'},{value:'klsx',label:'St. Louis radar (KLSX)'}]};
          renderWidgetsTab();
          const source=document.getElementById('tab-widgets').querySelectorAll('select').find(select=>select.children.some(option=>option.value==='klsx'));
          assert.ok(source);assert.equal(source.children.find(option=>option.selected).value,'national');
          source.value='klsx';source.onchange({target:source});
          assert.equal(config.widget_settings.weatherradar_1.source,'klsx');
          renderWidgetsTab();
          assert.equal(document.getElementById('tab-widgets').querySelectorAll('select').find(select=>select.children.some(option=>option.value==='klsx')).children.find(option=>option.selected).value,'klsx');
        """)

    def test_saved_preview_area_survives_reload_and_content_size_changes(self):
        self.run_js(r"""
          state={};config={active_page:'default',widget_positions:{a:{x:.1,y:.1,anchor:'nw',page:'default'}},widget_settings:{a:{font_scale:1}}};
          meta={widget_bounds:{page:'default',width:1000,height:500,widgets:{a:{x:.1,y:.1,width:.3,height:.2,raw_x:.1,raw_y:.1,raw_width:.3,raw_height:.2,position:{x:.1,y:.1,anchor:'nw'}}}}};
          const target={x:.2,y:.3,width:.25,height:.15};applyPreviewRect('a',target);
          config=JSON.parse(JSON.stringify(config));previewRects={};meta.widget_bounds.widgets.a.width=.8;meta.widget_bounds.widgets.a.height=.6;
          assert.deepEqual(previewWidgetRect('a'),target);
          config.widget_positions.a.anchor='se';assert.notDeepEqual(previewWidgetRect('a'),target);
        """)

    def test_backup_save_chooser_uses_full_server_copy_and_keeps_edits(self):
        self.run_js(r"""
          state={};config={widget_positions:{},widget_settings:{},FMP_API_KEY:'__CONFIGURED__'};setDirty();
          const order=[];let written;
          global.window={showSaveFilePicker:async()=>{order.push('choose');return {createWritable:async()=>({write:async data=>{written=await data.text()},close:async()=>{order.push('close')},abort:async()=>{}})}}};
          fetch=async url=>{order.push(url);return {ok:true,json:async()=>({filename:'backup.json',config:{...config,FMP_API_KEY:'test-secret'}})}};
          assert.equal(await createBackupFile(),true);
          assert.deepEqual(order,['choose','/api/backup/export','close']);
          assert.equal(JSON.parse(written).FMP_API_KEY,'test-secret');assert.equal(dirty,true);assert.equal(busy,false);
          window.showSaveFilePicker=async()=>{throw Object.assign(new Error('cancelled'),{name:'AbortError'})};
          assert.equal(await createBackupFile(),false);assert.equal(order.length,3);assert.equal(busy,false);
        """)

    def test_backup_import_validates_before_confirmation_or_changes(self):
        self.run_js(r"""
          state={};config={background_mode:'Image'};setDirty();const order=[];
          global.window={confirm:()=>{order.push('confirm');return false}};
          fetch=async url=>{order.push(url);return {ok:true,json:async()=>({widget_count:2})}};
          callAction=async(action,payload)=>{order.push(action);assert.equal(payload.name,'chosen.json');return true};
          const file={name:'chosen.json',size:50,text:async()=>'\uFEFF{"widget_positions":{},"widget_settings":{}}'};
          assert.equal(await restoreBackupFile(file),false);assert.deepEqual(order,['/api/backup/validate','confirm']);
          window.confirm=()=>true;assert.equal(await restoreBackupFile(file),true);assert.equal(order.at(-1),'restore_backup_file');
          const count=order.length;file.text=async()=>'{invalid';assert.equal(await restoreBackupFile(file),false);
          assert.equal(order.length,count);assert.equal(dirty,true);assert.equal(config.background_mode,'Image');assert.equal(busy,false);
        """)

    def test_page_draft_does_not_display_another_pages_image(self):
        self.run_js(r"""
          state={};config={active_page:'default',widget_positions:{a:{page:'default'},b:{page:'other'}}};
          meta={active_page:'default',widget_bounds:{page:'default',widgets:{}}};selectedNames.add('a');previewRects.a={x:1};
          selectPreviewPage('other');assert.equal(selectedNames.size,0);assert.deepEqual(previewRects,{});
          assert.equal(img.style.visibility,'hidden');assert.match(document.getElementById('preview-hint').textContent,/save changes/i);
          meta.active_page='other';renderPreviewWidgets();assert.equal(img.style.visibility,'');
        """)

    def test_widget_assigned_to_active_page_appears_before_saving(self):
        self.run_js(r"""
          state={};config={active_page:'default',widget_positions:{a:{page:'default'},b:{page:'other'}}};
          meta={widget_pages:{a:'default',b:'other'},widget_bounds:{page:'default',widgets:{a:{}}}};
          assert.equal(previewWidgetVisible('b'),false);config.widget_positions.b.page='default';
          assert.equal(previewWidgetVisible('b'),true);config.widget_positions.a.page='other';
          assert.equal(previewWidgetVisible('a'),false);
        """)

    def test_remote_audio_controls_update_saved_config(self):
        self.run_js(r"""
          state={};activeTab='remote-audio';config={remote_audio:{airplay_enabled:false,cast_enabled:false}};
          meta={remote_audio_status:{airplay:{state:'off',detail:'Disabled'},cast:{state:'off',detail:'Disabled'}}};
          renderRemoteAudioTab();
          const controls=document.getElementById('tab-remote-audio').querySelectorAll('input');
          assert.equal(controls.length,6);
          controls[0].checked=true;controls[0].oninput({target:controls[0]});
          assert.equal(config.remote_audio.airplay_enabled,true);
          assert.equal(dirty,true);
        """)

    def test_nested_arrays_remain_objects_and_invalid_json_blocks_save(self):
        self.run_js(r"""
          state={};let result;const inputValue=[{league:'nfl',teams:['CHI']}];
          const editor=createGenericValueEditor(inputValue,value=>result=value,{key:'sports.configs'});
          const input=editor.querySelector('textarea');assert.deepEqual(JSON.parse(input.value),inputValue);
          input.value='[{"league":"mlb","teams":["CHC"]}]';input.oninput();
          assert.deepEqual(result,[{league:'mlb',teams:['CHC']}]);
          input.value='[{';input.oninput();let calls=0;fetch=async()=>{calls++;throw Error('unexpected')};
          assert.equal(await saveConfig(),false);assert.equal(calls,0);assert.equal(dirty,true);
          const restored=createGenericValueEditor(result,()=>{},{key:'sports.configs'});
          assert.equal(restored.querySelector('textarea').value,'[{');
        """)

    def test_sports_controls_save_team_arrays(self):
        self.run_js(r"""
          state={};const settings={configs:[{league:'nfl',teams:['CHI']}]};
          const editor=createSportsEditor(settings,'sports_1');
          const teams=editor.querySelector('input');teams.value='chi, GB; chi';teams.oninput({target:teams});
          assert.deepEqual(settings.configs,[{league:'nfl',teams:['CHI','GB']}]);assert.equal(dirty,true);
          const league=editor.querySelector('select');league.value='mlb';league.onchange({target:league});
          assert.equal(settings.configs[0].league,'mlb');
        """)

    def test_failed_save_stops_dependent_action_and_keeps_edits(self):
        self.run_js(r"""
          state={};config={background_mode:'Image'};setDirty();const calls=[];
          fetch=async(url)=>{calls.push(url);return {ok:false,text:async()=>'{"error":"Unavailable"}'}};
          assert.equal(await callAction('save_profile',{name:'home'}),false);
          assert.deepEqual(calls,['/api/config']);assert.equal(dirty,true);assert.equal(busy,false);
          assert.equal(config.background_mode,'Image');
        """)

    def test_diagnostics_refresh_keeps_unsaved_config(self):
        self.run_js(r"""
          state={};config={background_mode:'Image'};setDirty();renderAll=()=>{};
          fetch=async()=>({ok:true,json:async()=>({config:{background_mode:'None'},meta:{diagnostics_lines:['new']}})});
          assert.equal(await loadState(),true);assert.equal(config.background_mode,'Image');
          assert.deepEqual(meta.diagnostics_lines,['new']);assert.equal(dirty,true);
        """)

    def test_drag_preserves_anchor_and_marks_layout_dirty(self):
        self.run_js(r"""
          state={};config={widget_positions:{sports_1:{x:0.7,y:0.2,anchor:'ne'}}};
          const element=new Element();element.dataset.name='sports_1';
          startDrag({button:0,currentTarget:element,clientX:500,clientY:100,pointerId:1,preventDefault(){}});
          listeners.pointermove({pointerId:1,clientX:600,clientY:150});
          const position=config.widget_positions.sports_1;
          assert.ok(Math.abs(position.x-0.8)<1e-9);assert.ok(Math.abs(position.y-0.3)<1e-9);
          assert.equal(position.anchor,'ne');assert.equal(dirty,true);
        """)


    def test_group_drag_preserves_offsets_and_undo_redo_and_cancel(self):
        self.run_js(r"""
          state={};config={widget_positions:{a:{x:.1,y:.1,anchor:'nw',width:.1,height:.1},b:{x:.5,y:.2,anchor:'center',width:.1,height:.1}}};
          renderPreviewWidgets();selectedNames=new Set(['a','b']);
          const element=overlay.children.find(e=>e.dataset.name==='a'),before=JSON.stringify(config.widget_positions);
          const original=Object.fromEntries(['a','b'].map(n=>[n,previewWidgetRect(n)]));
          const event={button:0,currentTarget:element,clientX:100,clientY:50,pointerId:1,preventDefault(){}};
          startDrag(event);updateDrag({pointerId:1,clientX:170,clientY:90});endDrag({pointerId:1});
          const a=previewWidgetRect('a'),b=previewWidgetRect('b');
          assert.ok(Math.abs((a.x-original.a.x)-(b.x-original.b.x))<1e-8);
          assert.ok(Math.abs((a.y-original.a.y)-(b.y-original.b.y))<1e-8);
          assert.ok(a.x>original.a.x);assert.equal(config.widget_positions.b.anchor,'center');assert.equal(layoutUndo.length,1);
          const after=JSON.stringify(config.widget_positions);undoLayout();assert.equal(JSON.stringify(config.widget_positions),before);
          redoLayout();assert.equal(JSON.stringify(config.widget_positions),after);
          startDrag(event);updateDrag({pointerId:1,clientX:200,clientY:140});cancelDrag();
          assert.equal(JSON.stringify(config.widget_positions),after);assert.equal(layoutUndo.length,1);
        """)

    def test_group_collision_is_atomic_and_empty_space_between_members_is_allowed(self):
        self.run_js(r"""
          state={};config={widget_positions:{a:{x:.1,y:.1,width:.1,height:.1},b:{x:.7,y:.1,width:.1,height:.1},obstacle:{x:.4,y:.3,width:.1,height:.1}}};
          selectedNames=new Set(['a','b']);const starts=movableSelection('a');
          assert.equal(movePreviewSelection(starts,0,.2).blocked,false);
          const before=JSON.stringify(config.widget_positions);
          assert.equal(movePreviewSelection(starts,.25,.2).blocked,true);assert.equal(JSON.stringify(config.widget_positions),before);
          assert.equal(movePreviewSelection(starts,5,0,{clamp:true}).blocked,false);
          assert.ok(Math.abs(previewWidgetRect('b').x+.1-1)<1e-8);
          assert.ok(Math.abs(previewWidgetRect('b').x-previewWidgetRect('a').x-.6)<1e-8);
        """)

    def test_group_keyboard_nudge_moves_selected_only_and_ignores_locked_and_hidden(self):
        self.run_js(r"""
          state={};config={widget_positions:{a:{x:.1,y:.1,width:.1,height:.1},b:{x:.5,y:.1,width:.1,height:.1},locked:{x:.7,y:.4,locked:true},hidden:{x:.2,y:.5,page:'other'}}};
          selectedNames=new Set(['a','b','locked','hidden','removed']);renderPreviewWidgets();
          overlay.children.find(e=>e.dataset.name==='a').onkeydown({key:'ArrowRight',shiftKey:true,preventDefault(){}});
          assert.ok(Math.abs(config.widget_positions.a.x-.11)<1e-8);assert.ok(Math.abs(config.widget_positions.b.x-.51)<1e-8);
          assert.equal(config.widget_positions.locked.x,.7);assert.equal(config.widget_positions.hidden.x,.2);
          assert.deepEqual([...selectedNames],['a','b']);assert.equal(layoutUndo.length,1);
        """)

    def test_named_groups_expand_movement_but_not_resize_selection(self):
        self.run_js(r"""
          state={};config={widget_positions:{a:{x:.1,y:.1,width:.1,height:.1,group:'Morning'},b:{x:.5,y:.1,width:.1,height:.1,group:'Morning'},locked:{x:.7,y:.4,locked:true,group:'Morning'},hidden:{x:.2,y:.5,page:'other',group:'Morning'}}};
          renderPreviewWidgets();const element=overlay.children.find(e=>e.dataset.name==='a');
          const event={button:0,currentTarget:element,clientX:100,clientY:50,pointerId:1,preventDefault(){}};
          startDrag(event);assert.deepEqual([...selectedNames],['a','b']);updateDrag({pointerId:1,clientX:150,clientY:80});endDrag({pointerId:1});
          assert.ok(config.widget_positions.a.x>.1);assert.ok(config.widget_positions.b.x>.5);
          assert.equal(config.widget_positions.locked.x,.7);assert.equal(config.widget_positions.hidden.x,.2);
          startDrag({...event,resize:true});assert.deepEqual([...selectedNames],['a']);assert.deepEqual(Object.keys(dragState.starts),['a']);cancelDrag();
        """)

    def test_glass_card_uses_rendered_bounds_and_accepts_resize_after_reload(self):
        self.run_js(r"""
          state={};config={liquid_glass:true,widget_positions:{time_1:{x:.1,y:.1,anchor:'nw'}},widget_settings:{time_1:{}}};
          config.widget_positions.time_1.display_frame={glass_slot:'time',signature:layoutFrameSignature('time_1')};
          meta={widget_bounds:{page:'default',width:1000,height:500,widgets:{time_1:{x:.1,y:.1,width:.3,height:.2,raw_x:.1,raw_y:.1,raw_width:.04,raw_height:.02,position:{x:.1,y:.1,anchor:'nw'}}}}};
          const before=previewWidgetRect('time_1');assert.equal(before.width,.3);
          const element=new Element();element.dataset.name='time_1';
          startDrag({button:0,currentTarget:element,clientX:400,clientY:150,pointerId:1,resize:true,preventDefault(){}});
          updateDrag({pointerId:1,clientX:430,clientY:160});endDrag({pointerId:1});
          config=JSON.parse(JSON.stringify(config));previewRects={};
          assert.ok(previewWidgetRect('time_1').width>.3);
          assert.equal(config.widget_positions.time_1.display_frame.glass_slot,undefined);
        """)

    def test_remote_moves_reject_collisions_and_screen_overflow(self):
        self.run_js(r"""
          state={};config={widget_positions:{time_1:{x:0.1,y:0.1,anchor:'nw'},time_2:{x:0.4,y:0.1,anchor:'nw'}}};
          assert.equal(movePreviewWidget('time_1',0.35,0.1),false);
          assert.equal(config.widget_positions.time_1.x,0.1);assert.equal(dirty,false);
          assert.equal(movePreviewWidget('time_1',0.95,0.1),false);
          assert.equal(movePreviewWidget('time_1',0.1,0.4),true);
          assert.equal(config.widget_positions.time_1.y,0.4);assert.equal(dirty,true);
        """)

    def test_remote_preview_uses_displayed_bounds_and_excludes_hidden_widgets(self):
        self.run_js(r"""
          state={};config={widget_positions:{time_1:{x:0.5,y:0.5,anchor:'center'},time_2:{x:0.5,y:0.5,anchor:'nw'}}};
          meta={widget_bounds:{page:'default',widgets:{time_1:{x:0.2,y:0.3,width:0.3,height:0.12,position:{x:0.5,y:0.5,anchor:'center'}}}}};
          renderPreviewWidgets();assert.equal(overlay.children.length,1);
          const box=overlay.children[0];assert.equal(box.style.width,'30%');
          assert.ok(Math.abs(parseFloat(box.style.left)-20)<1e-9);
          assert.equal(movePreviewWidget('time_1',0.5,0.6),true);
          positionPreviewElement(box,'time_1');assert.ok(Math.abs(parseFloat(box.style.top)-40)<1e-9);
        """)

    def test_resize_is_collision_limited_and_undo_redo_restores_geometry(self):
        self.run_js(r"""
          state={};config={widget_positions:{a:{x:.1,y:.1,anchor:'nw'},b:{x:.4,y:.1,anchor:'nw'}},widget_settings:{}};
          meta={widget_bounds:{page:'default',widgets:{a:{x:.1,y:.1,width:.2,height:.2,raw_x:.1,raw_y:.1,raw_width:.2,raw_height:.2,position:{x:.1,y:.1,anchor:'nw'}},b:{x:.4,y:.1,width:.2,height:.2,raw_x:.4,raw_y:.1,raw_width:.2,raw_height:.2,position:{x:.4,y:.1,anchor:'nw'}}}}};
          const element=new Element();element.dataset.name='a';const before=JSON.stringify(config.widget_positions);
          startDrag({button:0,currentTarget:element,clientX:300,clientY:150,pointerId:1,resize:true,preventDefault(){}});
          updateDrag({pointerId:1,clientX:900,clientY:450});
          assert.ok(previewWidgetRect('a').width<=.3+1e-8);assert.equal(previewWidgetRect('b').x,.4);
          endDrag({pointerId:1});assert.equal(layoutUndo.length,1);
          const after=JSON.stringify(config.widget_positions);assert.notEqual(before,after);
          undoLayout();assert.equal(JSON.stringify(config.widget_positions),before);
          redoLayout();assert.equal(JSON.stringify(config.widget_positions),after);
          assert.ok(Math.abs(config.widget_positions.a.fit_scale_x-previewWidgetRect('a').width/.2)<1e-8);
        """)

    def test_cancel_resize_restores_dirty_state_and_noop_has_no_history(self):
        self.run_js(r"""
          state={};config={widget_positions:{a:{x:.1,y:.1,anchor:'nw'}},widget_settings:{}};
          meta={widget_bounds:{page:'default',widgets:{a:{x:.1,y:.1,width:.2,height:.2,raw_x:.1,raw_y:.1,raw_width:.2,raw_height:.2,position:{x:.1,y:.1,anchor:'nw'}}}}};
          const element=new Element();element.dataset.name='a';const event={button:0,currentTarget:element,clientX:300,clientY:150,pointerId:1,resize:true,preventDefault(){}};
          startDrag(event);endDrag({pointerId:1});assert.equal(layoutUndo.length,0);assert.equal(dirty,false);
          const before=JSON.stringify(config);startDrag(event);updateDrag({pointerId:1,clientX:330,clientY:180});cancelDrag();
          assert.equal(JSON.stringify(config),before);assert.equal(dirty,false);assert.equal(layoutUndo.length,0);
        """)

    def test_equal_spacing_is_atomic_and_undoable(self):
        self.run_js(r"""
          state={};config={widget_positions:{a:{x:.1,y:.1,width:.1,height:.1},b:{x:.3,y:.1,width:.1,height:.1},c:{x:.8,y:.1,width:.1,height:.1}}};
          selectedNames=new Set(['a','b','c']);arrangePreviewSelection('space_x');
          assert.ok(Math.abs(previewWidgetRect('b').x-.45)<1e-8);assert.equal(layoutUndo.length,1);
          undoLayout();assert.equal(config.widget_positions.b.x,.3);
          config.widget_positions.obstacle={x:.45,y:.1,width:.1,height:.1};
          const before=JSON.stringify(config);arrangePreviewSelection('space_x');assert.equal(JSON.stringify(config),before);
        """)

    def test_calendar_fields_keep_objects_and_private_url_identity(self):
        self.run_js(r"""
          state={};const settings={feeds:[{name:'Home',url:'__CONFIGURED__',color:'#00ffff',_source_index:0},{name:'Work',url:'__CONFIGURED__',color:'#ff0000',_source_index:1}]};
          renderWidgetsTab=()=>{};const editor=createCalendarEditor(settings,'ical_1');
          const inputs=editor.querySelectorAll('input');assert.equal(inputs[2].type,'password');
          inputs[0].value='Family';inputs[0].oninput({target:inputs[0]});assert.equal(settings.feeds[0].name,'Family');
          editor.querySelectorAll('button').find(b=>b.textContent==='Remove calendar').onclick();
          assert.equal(settings.feeds.length,1);assert.equal(settings.feeds[0]._source_index,1);assert.equal(settings.feeds[0].url,'__CONFIGURED__');
          assert.equal(editor.querySelectorAll('textarea').length,0);
        """)

    def test_agenda_url_edits_survive_rerender_and_test_does_not_save(self):
        self.run_js(r"""
          state={};const settings={urls:['__CONFIGURED__','__CONFIGURED__']};config={widget_settings:{dailyagenda_1:settings}};renderWidgetsTab=()=>{};
          let editor=createCalendarEditor(settings,'dailyagenda_1');editor.querySelectorAll('button').find(b=>b.textContent==='Remove calendar').onclick();
          editor=createCalendarEditor(settings,'dailyagenda_1');const input=editor.querySelector('input');assert.equal(input.value,'__CONFIGURED__');assert.equal(settings.urls[0]._source_index,1);
          const calls=[];fetch=async(url,options)=>{calls.push([url,JSON.parse(options.body)]);return {ok:true,json:async()=>({timezone:'US/Central',events:['Today: Holiday'],warning:''})}};
          await editor.querySelectorAll('button').find(b=>b.textContent==='Test calendar').onclick();
          assert.equal(calls.length,1);assert.equal(calls[0][0],'/api/calendar-preview');assert.equal(dirty,true);
          assert.ok(editor.querySelectorAll('p').some(p=>p.textContent.includes('Holiday')));
        """)


    def test_calendar_height_changes_independently_and_saves_without_font_changes(self):
        self.run_js(r"""
config={widget_positions:{ical_1:{x:.1,y:.1,anchor:'nw',page:'default',fit_scale_x:.5,fit_scale_y:.3}},widget_settings:{ical_1:{style:'Month Calendar',font_scale:1.5}},active_page:'default'};
meta={widget_bounds:{page:'default',width:1000,height:500,widgets:{ical_1:{x:.1,y:.1,width:.5,height:.3,raw_x:.1,raw_y:.1,raw_width:1,raw_height:1,position:{x:.1,y:.1,anchor:'nw'}}}}};
const before=previewWidgetRect('ical_1');
const element=new Element();element.dataset.name='ical_1';
startDrag({button:0,currentTarget:element,clientX:600,clientY:200,pointerId:1,resize:true,preventDefault(){}});
updateDrag({clientX:600,clientY:300,pointerId:1});
const after=previewWidgetRect('ical_1');
assert.equal(after.width,before.width);assert.ok(Math.abs(after.height-.5)<1e-8);
assert.equal(config.widget_settings.ical_1.font_scale,1.5);
endDrag({clientX:600,clientY:300,pointerId:1});
assert.ok(Math.abs(config.widget_positions.ical_1.fit_scale_y-.5)<1e-8);
assert.equal(layoutUndo.length,1);
setCalendarPreviewHeight('ical_1',60);
assert.ok(Math.abs(previewWidgetRect('ical_1').height-.6)<1e-8);
assert.equal(previewWidgetRect('ical_1').width,before.width);
""")


if __name__ == "__main__":
    unittest.main()

