"""The streak pet worn over the Spark widget: dress, restore, recycle, fall back.

Compiles the production Seriychik.java against small android doubles and drives
the container path the way the widget assembly, the inbox bind and the resource
callback do: the manul is laid over the native widget inside the `xkg` container,
the native children are hidden and given back, a recycled row is dressed again,
and a preset that cannot be honoured falls back to the bundled manul.
"""
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

STUBS = {
    "android/content/res/Resources.java": """package android.content.res;
public class Resources {
 public static java.util.Map<String,Integer> ids=new java.util.HashMap<>();
 public int getIdentifier(String n,String k,String p){return ids.getOrDefault(n,0);}
 public String getResourceEntryName(int id){for(java.util.Map.Entry<String,Integer> e:ids.entrySet())if(e.getValue()==id)return e.getKey();throw new RuntimeException("no name");}
}""",
    "android/content/Context.java": """package android.content;
public class Context {
 public android.content.res.Resources getResources(){return new android.content.res.Resources();}
 public String getPackageName(){return "test";}
 public android.content.res.AssetManager getAssets(){return new android.content.res.AssetManager();}
 public android.content.ContentResolver getContentResolver(){return new android.content.ContentResolver();}
}""",
    "android/content/res/AssetManager.java": """package android.content.res;
public class AssetManager {
 public static final java.util.List<String> opened=new java.util.ArrayList<>();
 public static String current;
 public java.io.InputStream open(String n){current=n;opened.add(n);return new java.io.ByteArrayInputStream(new byte[]{1});}}""",
    "android/content/ContentResolver.java": """package android.content;
public class ContentResolver {public java.io.InputStream openInputStream(android.net.Uri u){return new java.io.ByteArrayInputStream(new byte[]{1});}}""",
    "android/net/Uri.java": "package android.net;public class Uri {}",
    "android/content/SharedPreferences.java": """package android.content;
public interface SharedPreferences {
 String getString(String k,String d);
 Editor edit();
 interface Editor {Editor putString(String k,String v);void apply();}
}""",
    "android/os/Looper.java": """package android.os;
public class Looper {private static final Looper MAIN=new Looper();public static Looper getMainLooper(){return MAIN;}}""",
    "android/os/Handler.java": """package android.os;
public class Handler {public Handler(Looper l){}public boolean post(Runnable r){r.run();return true;}}""",
    "android/graphics/Bitmap.java": """package android.graphics;
public class Bitmap {public boolean recycled;public String source;public boolean isRecycled(){return recycled;}}""",
    "android/graphics/BitmapFactory.java": """package android.graphics;
public class BitmapFactory {
 public static class Options {public boolean inJustDecodeBounds;public int outWidth=64,outHeight=64,inSampleSize=1;}
 public static Bitmap decodeStream(java.io.InputStream in){Bitmap b=new Bitmap();b.source=android.content.res.AssetManager.current;return b;}
 public static Bitmap decodeFile(String p,Options o){if(o.inJustDecodeBounds)return null;Bitmap b=new Bitmap();b.source="file:"+p;return b;}
}""",
    "android/graphics/drawable/Drawable.java": "package android.graphics.drawable;public class Drawable {}",
    "android/graphics/drawable/BitmapDrawable.java": """package android.graphics.drawable;
public class BitmapDrawable extends Drawable {public final android.graphics.Bitmap bitmap;
 public BitmapDrawable(android.content.res.Resources r,android.graphics.Bitmap b){bitmap=b;}}""",
    "android/view/View.java": """package android.view;
public class View {
 public static final int VISIBLE=0,INVISIBLE=4,GONE=8,NO_ID=-1;
 private final android.content.Context context;public ViewGroup parent;private int id=-1,visibility=0;
 private final java.util.Map<Integer,Object> tags=new java.util.HashMap<>();
 public View(android.content.Context c){context=c;}
 public android.content.Context getContext(){return context;}
 public android.content.res.Resources getResources(){return context.getResources();}
 public void setId(int n){id=n;}public int getId(){return id;}
 public View findViewById(int n){return n==id?this:null;}
 public ViewGroup getParent(){return parent;}
 public Object getTag(int k){return tags.get(k);}public void setTag(int k,Object v){tags.put(k,v);}
 public boolean isAttachedToWindow(){return true;}
 public int getVisibility(){return visibility;}public void setVisibility(int n){visibility=n;}
}""",
    "android/view/ViewGroup.java": """package android.view;
public class ViewGroup extends View {
 public static class LayoutParams {public static final int MATCH_PARENT=-1,WRAP_CONTENT=-2;public int width,height;
  public LayoutParams(int w,int h){width=w;height=h;}}
 public interface OnHierarchyChangeListener {void onChildViewAdded(View p,View c);void onChildViewRemoved(View p,View c);}
 private final java.util.List<View> children=new java.util.ArrayList<>();private OnHierarchyChangeListener hierarchy;
 public ViewGroup(android.content.Context c){super(c);}
 public int getChildCount(){return children.size();}public View getChildAt(int n){return n>=0&&n<children.size()?children.get(n):null;}
 public void addView(View v,LayoutParams p){children.add(v);v.parent=this;if(hierarchy!=null)hierarchy.onChildViewAdded(this,v);}
 public void removeView(View v){if(children.remove(v)){v.parent=null;if(hierarchy!=null)hierarchy.onChildViewRemoved(this,v);}}
 public void bringChildToFront(View v){if(children.remove(v))children.add(v);}
 public void setOnHierarchyChangeListener(OnHierarchyChangeListener l){hierarchy=l;}
 @Override public View findViewById(int n){View own=super.findViewById(n);if(own!=null)return own;for(View v:children){View f=v.findViewById(n);if(f!=null)return f;}return null;}
}""",
    "android/widget/FrameLayout.java": """package android.widget;
public class FrameLayout extends android.view.ViewGroup {public FrameLayout(android.content.Context c){super(c);}}""",
    "android/widget/ImageView.java": """package android.widget;
public class ImageView extends android.view.View {
 public enum ScaleType {FIT_CENTER,CENTER}
 private android.graphics.drawable.Drawable image;private ScaleType scale=ScaleType.FIT_CENTER;
 public ImageView(android.content.Context c){super(c);}
 public void setImageDrawable(android.graphics.drawable.Drawable d){image=d;}
 public android.graphics.drawable.Drawable getDrawable(){return image;}
 public void setScaleType(ScaleType s){scale=s;}public ScaleType getScaleType(){return scale;}
}""",
    # ---- the mod's own collaborators, in outline
    "cat/narezany/margyt/AccountAppearance.java": """package cat.narezany.margyt;
import android.content.*;import java.io.File;import java.util.HashMap;import java.util.Map;
public class AccountAppearance {
 static final Map<String,String> store=new HashMap<>();
 public static SharedPreferences prefs(Context c){return new SharedPreferences(){
  public String getString(String k,String d){return store.getOrDefault(k,d);}
  public Editor edit(){return new Editor(){public Editor putString(String k,String v){store.put(k,v);return this;}public void apply(){}};}
 };}
 public static File file(Context c,String n){return new File(System.getProperty("java.io.tmpdir"),"seriychik-test-"+n);}
}""",
    "cat/narezany/margyt/Mine.java": "package cat.narezany.margyt;public class Mine {public static boolean supporter;public static boolean holds(String b){return supporter;}}",
    "cat/narezany/margyt/Tester.java": "package cat.narezany.margyt;public class Tester {public static final String SUPPORTER=\"supporter\";}",
    "cat/narezany/margyt/TilcayoRun.java": "package cat.narezany.margyt;import android.content.Context;import android.graphics.Bitmap;public class TilcayoRun {public static Bitmap picture(Context c,String s){return new Bitmap();}}",
    "cat/narezany/margyt/Diary.java": "package cat.narezany.margyt;public class Diary {public static void note(String s){throw new AssertionError(s);}public static void detail(String s){}}",
    "cat/narezany/margyt/Local.java": "package cat.narezany.margyt;public class Local {public static String of(String s){return s;}}",
    "cat/narezany/margyt/Text.java": "package cat.narezany.margyt;public class Text {public static final String SERIYCHIK_PULSE=\"pulse\",SERIYCHIK_STANDARD=\"standard\";}",
    "cat/narezany/margyt/Margy.java": "package cat.narezany.margyt;import android.content.Context;public class Margy {public static Context context;public static Context context(){return context;}}",
}

HARNESS = '''package cat.narezany.margyt;
import android.view.*;import android.widget.*;import android.graphics.drawable.*;
public class SeriychikCheck{
 static android.content.Context c=new android.content.Context();
 static int seq=5000;
 static void ck(boolean b,String s){if(!b)throw new AssertionError(s);}
 static int id(String n){return android.content.res.Resources.ids.computeIfAbsent(n,k->seq++);}
 static ViewGroup box(){
  FrameLayout root=new FrameLayout(c);
  FrameLayout container=new FrameLayout(c);container.setId(id("xkg"));
  View kit=new View(c);container.addView(kit,new ViewGroup.LayoutParams(60,60));
  root.addView(container,new ViewGroup.LayoutParams(60,60));
  return root;
 }
 static ViewGroup containerOf(ViewGroup root){return (ViewGroup)root.findViewById(id("xkg"));}
 static View overlayOf(ViewGroup container){
  for(int i=0;i<container.getChildCount();i++){View v=container.getChildAt(i);if(v instanceof ImageView)return v;}
  return null;
 }
 static String sourceOf(View worn){return ((BitmapDrawable)((ImageView)worn).getDrawable()).bitmap.source;}
 static String sourceOf(android.graphics.Bitmap worn){return worn==null?null:worn.source;}
 public static void main(String[] args){
  Margy.context=c;
  android.content.res.Resources.ids.put("xkg",id("xkg"));
  // pulse is the default: the manul is laid over the widget, the native child hidden
  ViewGroup root=box();ViewGroup container=containerOf(root);View kit=container.getChildAt(0);
  Seriychik.widget(new Object(),root);
  ck(container.getChildCount()==2,"overlay added over the widget");
  View overlay=overlayOf(container);
  ck(overlay!=null&&((ImageView)overlay).getDrawable() instanceof BitmapDrawable,"the manul picture is worn");
  ck(kit.getVisibility()==View.INVISIBLE,"the native widget is hidden, not removed");
  ck(container.getChildAt(container.getChildCount()-1)==overlay,"the overlay stays on top");
  // a view the widget adds later is hidden too and never covers the overlay
  View late=new View(c);container.addView(late,new ViewGroup.LayoutParams(60,60));
  ck(late.getVisibility()==View.INVISIBLE,"a late native child is hidden");
  ck(container.getChildAt(container.getChildCount()-1)==overlay,"the overlay is still on top after a late child");
  // wearing again is a no-op while it is still ours
  int count=container.getChildCount();Seriychik.widget(new Object(),root);
  ck(container.getChildCount()==count,"re-wearing adds nothing while still worn");
  // standard mode takes the overlay off and gives the native children back
  Seriychik.setMode(c,Seriychik.MODE_STANDARD);
  ck(overlayOf(container)==null,"standard removes the overlay");
  ck(container.getChildCount()==2,"both native children remain");
  ck(kit.getVisibility()==View.VISIBLE&&late.getVisibility()==View.VISIBLE,"the native children are given back visible");
  // back to pulse dresses it again on the next frame's pass; a recycled row is noticed on bind
  Seriychik.setMode(c,Seriychik.MODE_PULSE);
  Seriychik.box(container); // the frame pass meets the container again
  overlay=overlayOf(container);ck(overlay!=null,"pulse dresses the container again");
  // a resource landing makes the widget show its own picture again, without
  // adding a view: the next pass must put it back down, not leave it showing
  kit.setVisibility(View.VISIBLE);
  Seriychik.box(container);
  ck(kit.getVisibility()==View.INVISIBLE,"a native child shown again is hidden again");
  ck(container.getChildAt(container.getChildCount()-1)==overlayOf(container),"the overlay is back on top");
  container.removeView(overlay); // the widget cleared the container
  ck(overlayOf(container)==null,"native cleared the overlay");
  Seriychik.bind(root);
  ck(overlayOf(container)!=null,"bind dresses a recycled row again");
  // the widget going away lets the container go
  Object assem=new Object();Seriychik.widget(assem,root);
  Seriychik.widgetGone(assem);
  ck(overlayOf(container)==null&&kit.getVisibility()==View.VISIBLE,"widgetGone restores the container");
  // gold without a supporter falls back to the bundled manul, still a picture
  Mine.supporter=false;Seriychik.setPreset(c,Seriychik.GOLD);
  Seriychik.widget(new Object(),root);
  overlay=overlayOf(container);
  ck(overlay!=null&&((ImageView)overlay).getDrawable() instanceof BitmapDrawable,"gold falls back to the manul");
  // ... but the locked gold tile still previews the gold picture, not the ordinary manul
  android.content.res.AssetManager.opened.clear();
  ck(Seriychik.previewFor(c,Seriychik.GOLD)!=null,"the gold tile has a picture");
  ck(android.content.res.AssetManager.opened.contains("margyt/manul_run_gold.png"),
     "the gold tile uses the gold asset");
  // with the supporter's rights the pet actually worn is the gold one
  Mine.supporter=true;Seriychik.setPreset(c,Seriychik.GOLD);
  ViewGroup goldRoot=box();
  Seriychik.widget(new Object(),goldRoot);
  ck("margyt/manul_run_gold.png".equals(sourceOf(overlayOf(containerOf(goldRoot)))),
     "the worn gold pet uses the gold asset");
  // the new year manul is a preset of its own and reads its own asset
  android.content.res.AssetManager.opened.clear();
  Seriychik.setPreset(c,Seriychik.NEWYEAR);
  ck(Seriychik.picture(c)!=null,"the new year preset has a picture");
  ck(android.content.res.AssetManager.opened.contains("margyt/manul_run_newyear.png"),
     "the new year preset uses its own asset");
  ViewGroup newyearRoot=box();
  Seriychik.widget(new Object(),newyearRoot);
  ck("margyt/manul_run_newyear.png".equals(sourceOf(overlayOf(containerOf(newyearRoot)))),
     "the worn new year pet uses its own asset");
  // the settings menu shows the chosen manul itself, not just the chat mockup's sticker
  ck("margyt/manul_run_newyear.png".equals(sourceOf(Seriychik.menuPicture(c))),
     "the menu preview shows the chosen manul");
  Seriychik.setMode(c,Seriychik.MODE_STANDARD);
  ck("margyt/manul_run_newyear.png".equals(sourceOf(Seriychik.menuPicture(c))),
     "the menu preview shows the manul in standard mode too");
  Seriychik.setMode(c,Seriychik.MODE_PULSE);
  // a custom file that is not there falls back to the manul as well
  Seriychik.file(c).delete();
  Seriychik.setPreset(c,Seriychik.CUSTOM);
  ck(Seriychik.picture(c)!=null,"custom with no file still gives the manul");
  // a custom file that is there is worn as it is, not the bundled manul
  java.io.File custom=Seriychik.file(c);
  custom.getParentFile().mkdirs();
  try{java.nio.file.Files.write(custom.toPath(),new byte[]{1});}catch(Exception e){throw new RuntimeException(e);}
  Seriychik.setPreset(c,Seriychik.CUSTOM);
  ViewGroup customRoot=box();
  Seriychik.widget(new Object(),customRoot);
  String customSource=sourceOf(overlayOf(containerOf(customRoot)));
  ck(customSource!=null&&customSource.startsWith("file:"),"the custom pet is worn");
  ck(!customSource.endsWith("margyt/manul_run.png"),"the custom pet is not replaced by the bundled manul");
  ck(sourceOf(Seriychik.menuPicture(c)).equals(customSource),"the menu preview shows the custom manul");
  custom.delete();
  // the inbox row and the conversation reach the same container
  ViewGroup rowRoot=box();Seriychik.row(rowRoot);
  ck(overlayOf(containerOf(rowRoot))!=null,"the inbox row dresses its container");
  ViewGroup chatRoot=box();Seriychik.chat(chatRoot);
  ck(overlayOf(containerOf(chatRoot))!=null,"the conversation dresses its container");
  // the container met on its own screen (the streak panel)
  ViewGroup panel=box();Seriychik.box(containerOf(panel));
  ck(overlayOf(containerOf(panel))!=null,"the streak panel container is dressed");
  // the assembly may hand its own view, and that view may be the container itself
  ViewGroup self=box();ViewGroup selfContainer=containerOf(self);
  Seriychik.widget(new Object(),selfContainer);
  ck(overlayOf(selfContainer)!=null,"a container passed as the assembly root is dressed");
 }
}'''


class SeriychikRuntimeTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "JDK required")
    def test_container_dress_restore_recycle_and_fallback(self):
        sources = dict(STUBS)
        sources["cat/narezany/margyt/Seriychik.java"] = (
            ROOT / "inject/java/cat/narezany/margyt/Seriychik.java").read_text()
        sources["cat/narezany/margyt/SeriychikCheck.java"] = HARNESS
        with tempfile.TemporaryDirectory() as directory:
            paths = []
            for name, content in sources.items():
                path = pathlib.Path(directory) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
                paths.append(str(path))
            result = subprocess.run(["javac", "-nowarn", "-d", directory, *paths],
                                    capture_output=True, text=True)
            self.assertEqual(0, result.returncode, result.stderr)
            result = subprocess.run(["java", "-cp", directory, "cat.narezany.margyt.SeriychikCheck"],
                                    capture_output=True, text=True)
            self.assertEqual(0, result.returncode, result.stderr)

    def test_settings_menu_draws_the_chosen_manul(self):
        """The menu has its own manul picture; the chat mockup alone is mode-gated."""
        activity = (ROOT / "inject/java/cat/narezany/margyt/SettingsActivity.java").read_text()
        self.assertIn("Seriychik.menuPicture(this)", activity)
        self.assertIn("card.addView(manul,", activity)
        self.assertIn("fillSeriychikTiles(strip)", activity)
        seriychik = (ROOT / "inject/java/cat/narezany/margyt/Seriychik.java").read_text()
        self.assertIn("public static Bitmap menuPicture(Context context)", seriychik)
        self.assertIn("return previewFor(context, preset(context));", seriychik)