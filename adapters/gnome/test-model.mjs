import assert from 'node:assert/strict';
import {area, rail, compatible, control, eligibleOwnedWindow, focusAllowed} from './pentad-tools@pentad.one/model.mjs';
const ctor = () => {};
assert(compatible('51.2', 'wayland', ctor));
for (const v of ['50.5', '52', '151', '51oops']) assert(!compatible(v, 'wayland', ctor));
assert(!compatible('51.2', 'x11', ctor));
assert(!compatible('51.2', null, ctor));
assert(!compatible('51.2', 'wayland', undefined));
// GNOME 51 removed Meta.is_wayland_compositor; no legacy function dependency.
import {readFileSync} from 'node:fs';
const implementation = readFileSync(new URL('./pentad-tools@pentad.one/extension.js', import.meta.url), 'utf8');
assert(!implementation.includes('is_wayland_compositor'));
assert(implementation.includes("GLib.getenv('XDG_SESSION_TYPE')"));
assert(implementation.includes('PENTAD_GNOME_PANEL_SIZE'));
assert(implementation.includes('if (win === this._window && this._desiredOpen) {'));
assert(implementation.includes('this._queueFocus()'));
assert(implementation.includes('this._clearFocus()'));
assert(!implementation.includes('win.activate('));
assert(implementation.includes('attempts++ >= 5'));
assert(implementation.includes('!this._owner?.owns_window(win)'));
assert.deepEqual(area({x:-1920,y:32,width:1920,height:1048}),{x:-1920,y:32,width:390,height:1048});
assert.deepEqual(rail({x:-1920,y:32,width:1920,height:1048},true),{x:-1530,y:520,width:8,height:72});
assert.deepEqual(rail({x:0,y:0,width:398,height:720},false),{x:0,y:324,width:8,height:72});
assert.equal(area({x:0,y:0,width:300,height:700}),null);
assert.equal(area({x:0,y:0,width:1920,height:200}),null);
assert.equal(area({x:0,y:NaN,width:1920,height:1048}),null);
assert.deepEqual(control('HI','DE\nHIDE\nH'),{messages:['HIDE','HIDE'],rest:'H'});
assert.deepEqual(control('FO','CUS\nHIDE\nF'),{messages:['FOCUS','HIDE'],rest:'F'});
assert.throws(()=>control('','HIDE\nRUN\n'));
assert.throws(()=>control('','FOCUS 4\n'));
assert.throws(()=>control('','FOCUS\nHACK'));

assert.throws(()=>control('','H'.repeat(257)));
let calls=0;
const owner={owns_window:(w)=>{calls++;return w.trusted}};
const win={get_client_type:()=>1,get_transient_for:()=>null,get_window_type:()=>0,trusted:true,
 get_pid:()=>{throw Error('PID must not be used')},get_title:()=>{throw Error('Title must not be used')}};
assert(eligibleOwnedWindow(owner,win,1,0));
assert(!eligibleOwnedWindow(owner,{...win,trusted:false},1,0));
assert(!eligibleOwnedWindow(owner,{...win,get_transient_for:()=>({})},1,0));
assert(!eligibleOwnedWindow(owner,{...win,get_window_type:()=>2},1,0));
const before=calls;assert(!eligibleOwnedWindow(owner,{...win,get_client_type:()=>2},1,0));assert.equal(calls,before);
console.log('GNOME model: version, multi-monitor geometry, bounded control, ownership checks PASS');

const dock={...win, get_window_type:()=>9, is_hidden:()=>false,
    get_compositor_private:()=>({mapped:true}), has_pointer:()=>true};
assert(focusAllowed(owner,dock,9,true,true,false));
assert(focusAllowed(owner,dock,9,true,true,true));
assert(!focusAllowed(owner,dock,9,true,false,false)); // hover/drag reveal
assert(!focusAllowed(owner,dock,9,false,true,true)); // hidden/locked/disabled
assert(!focusAllowed(owner,{...dock,trusted:false},9,true,true,true));
assert(!focusAllowed(owner,{...dock,is_hidden:()=>true},9,true,true,true));
assert(!focusAllowed(owner,{...dock,get_compositor_private:()=>({mapped:false})},9,true,true,true));
assert(!focusAllowed(owner,{...dock,has_pointer:()=>false},9,true,true,true));
assert(!focusAllowed(owner,{...dock,get_window_type:()=>0},9,true,true,true));
console.log('DOCK focus: only explicit mapped owned surface; no hover/drag/pointer-outside PASS');

const railStyle=readFileSync(new URL('./pentad-tools@pentad.one/stylesheet.css', import.meta.url), 'utf8');
assert(railStyle.includes('background-color: -st-accent-color'));
assert(railStyle.includes('-st-accent-fg-color'));
assert(!/#[0-9a-f]{6}/i.test(railStyle));
assert(railStyle.includes('min-width: 8px; min-height: 72px;'));
console.log('Native rail uses GNOME semantic accent colors, geometry unchanged PASS');
