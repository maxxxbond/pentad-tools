import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

export default class PentadPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();
        const page = new Adw.PreferencesPage({title: 'Tools panel'});
        const group = new Adw.PreferencesGroup({title: 'Left edge'});
        const hover = new Adw.SwitchRow({title: 'Open on hover', subtitle: 'Click the edge handle to open without hovering.'});
        settings.bind('hover-to-open', hover, 'active', Gio.SettingsBindFlags.DEFAULT);
        group.add(hover);
        page.add(group);
        window.add(page);
    }
}
