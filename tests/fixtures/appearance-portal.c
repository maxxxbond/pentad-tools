#include <gio/gio.h>
#include <stdio.h>
static int changed=0;
static const char *service="org.freedesktop.portal.Desktop", *path="/org/freedesktop/portal/desktop", *iface="org.freedesktop.portal.Settings", *ns="org.freedesktop.appearance";
static const char *xml="<node><interface name='org.freedesktop.portal.Settings'><method name='Read'><arg type='s' direction='in'/><arg type='s' direction='in'/><arg type='v' direction='out'/></method><method name='EmitChanges'/><signal name='SettingChanged'><arg type='s'/><arg type='s'/><arg type='v'/></signal></interface></node>";
static void method(GDBusConnection*c,const gchar*sender,const gchar*obj,const gchar*interface,const gchar*name,GVariant*params,GDBusMethodInvocation*inv,gpointer data){
 if(g_str_equal(name,"Read")){const gchar*n,*key;g_variant_get(params,"(&s&s)",&n,&key);GVariant*v=NULL;if(g_str_equal(n,ns)){if(g_str_equal(key,"color-scheme"))v=g_variant_new_uint32(changed?2:1);else if(g_str_equal(key,"contrast"))v=g_variant_new_uint32(changed?1:0);else if(g_str_equal(key,"accent-color"))v=changed?g_variant_new("(ddd)",.9,.1,.2):g_variant_new("(ddd)",.2,.4,.8);}if(!v){g_dbus_method_invocation_return_dbus_error(inv,"org.freedesktop.portal.Error.NotFound","unknown");return;}g_dbus_method_invocation_return_value(inv,g_variant_new("(v)",g_variant_new_variant(v)));return;}
 if(g_str_equal(name,"EmitChanges")){changed=1;g_dbus_method_invocation_return_value(inv,NULL);g_dbus_connection_emit_signal(c,NULL,path,iface,"SettingChanged",g_variant_new("(ssv)",ns,"color-scheme",g_variant_new_uint32(2)),NULL);g_dbus_connection_emit_signal(c,NULL,path,iface,"SettingChanged",g_variant_new("(ssv)",ns,"contrast",g_variant_new_uint32(1)),NULL);g_dbus_connection_emit_signal(c,NULL,path,iface,"SettingChanged",g_variant_new("(ssv)",ns,"accent-color",g_variant_new("(ddd)",.9,.1,.2)),NULL);}
}
static GDBusInterfaceVTable vt={method,NULL,NULL,{0}};
static void acquired(GDBusConnection*c,const gchar*n,gpointer data){GError*err=NULL;GDBusNodeInfo*info=g_dbus_node_info_new_for_xml(xml,&err);g_assert_no_error(err);guint id=g_dbus_connection_register_object(c,path,info->interfaces[0],&vt,NULL,NULL,&err);g_assert_no_error(err);g_assert(id);}
static void named(GDBusConnection*c,const gchar*n,gpointer data){puts("READY");fflush(stdout);}
int main(void){GMainLoop*loop=g_main_loop_new(NULL,FALSE);g_bus_own_name(G_BUS_TYPE_SESSION,service,G_BUS_NAME_OWNER_FLAGS_NONE,acquired,named,NULL,NULL,NULL);g_main_loop_run(loop);return 0;}
