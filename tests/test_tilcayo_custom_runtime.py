"""The running manuls' new skins and the picked picture's safe fallback.

Compiles the production ManulSkin.java against small android doubles: a file
that is gone, too large or not a picture must never replace the old one, and a
picture that was copied once must stay readable.
"""
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
JAVA = ROOT / "inject/java/cat/narezany/margyt"

STUBS = {
    "android/content/Context.java": """package android.content;
public class Context {
 public final java.io.File files=new java.io.File(System.getProperty("java.io.tmpdir"),
  "tilcayo-test-"+System.nanoTime());
 public java.io.File getFilesDir(){return files;}
 public ContentResolver getContentResolver(){return new ContentResolver();}
}""",
    "android/content/ContentResolver.java": """package android.content;
public class ContentResolver {
 public static byte[] bytes=new byte[]{1};
 public java.io.InputStream openInputStream(android.net.Uri u){
  return new java.io.ByteArrayInputStream(bytes);
 }
}""",
    "android/net/Uri.java": "package android.net;public class Uri {}",
    "android/graphics/Bitmap.java": """package android.graphics;
public class Bitmap {public boolean isRecycled(){return false;}}""",
    "android/graphics/BitmapFactory.java": """package android.graphics;
public class BitmapFactory {
 public static int width=64,height=64;
 public static class Options {public boolean inJustDecodeBounds;
  public int outWidth=width,outHeight=height,inSampleSize=1;}
 public static Bitmap decodeFile(String p,Options o){
  if(o.inJustDecodeBounds){o.outWidth=width;o.outHeight=height;return null;}
  return new Bitmap();
 }
}""",
    "cat/narezany/margyt/Diary.java": """package cat.narezany.margyt;
public class Diary {public static void note(String s){}}""",
}

HARNESS = """package cat.narezany.margyt;
import android.content.*;import java.io.*;
public class Check{
 static void ck(boolean b,String s){if(!b)throw new AssertionError(s);}
 public static void main(String[] a){
  Context c=new Context();android.net.Uri u=new android.net.Uri();
  File out=ManulSkin.file(c);
  ck(!out.isFile(),"a fresh install has no custom picture");
  ck(ManulSkin.read(out)==null,"no file gives no picture");
  ck(ManulSkin.stamp(out)==0L,"no file gives no stamp");
  ContentResolver.bytes=new byte[]{1,2,3,4};
  ck(ManulSkin.take(c,u,out),"a picked picture is copied");
  ck(out.isFile()&&ManulSkin.read(out)!=null,"the copied picture can be read");
  long stamp=ManulSkin.stamp(out);ck(stamp!=0L,"the copy has a stamp");
  File temporary=new File(out.getParentFile(),out.getName()+".tmp");
  ck(!temporary.isFile(),"no temporary file is left behind");
  ContentResolver.bytes=new byte[(int)ManulSkin.MOST_BYTES+1];
  ck(!ManulSkin.take(c,u,out),"an oversized picture is refused");
  ck(ManulSkin.stamp(out)==stamp,"the previous picture survives an oversized pick");
  ck(!temporary.isFile(),"no temporary file survives an oversized pick");
  android.graphics.BitmapFactory.width=0;
  ck(!ManulSkin.take(c,u,out),"a file that is not a picture is refused");
  ck(!temporary.isFile(),"no temporary file survives an unreadable pick");
  android.graphics.BitmapFactory.width=64;
  ck(ManulSkin.read(out)!=null,"the previous picture survives an unreadable pick");
 }
}"""


class TilcayoSkinTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "JDK required")
    def test_picked_picture_is_safe(self):
        with tempfile.TemporaryDirectory() as room:
            sources = pathlib.Path(room)
            for name, body in STUBS.items():
                target = sources / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(body, encoding="utf-8")
            shutil.copy(JAVA / "ManulSkin.java", sources / "cat/narezany/margyt/ManulSkin.java")
            (sources / "cat/narezany/margyt/Check.java").write_text(HARNESS, encoding="utf-8")
            files = [str(path) for path in sources.rglob("*.java")]
            build = subprocess.run(["javac", "-encoding", "UTF-8", "-d", room] + files,
                                   capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run(["java", "-cp", room, "cat.narezany.margyt.Check"],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_skins_are_wired_through_the_settings_and_the_build(self):
        run = (JAVA / "TilcayoRun.java").read_text(encoding="utf-8")
        self.assertIn('SKINS = {"classic", "gold", "newyear", "custom"}', run)
        self.assertIn('static final String NEWYEAR = "newyear"', run)
        self.assertIn('static final String CUSTOM = "custom"', run)
        self.assertIn('"margyt/manul_run_" + skin + ".png"', run)
        self.assertIn("ManulSkin.read(ManulSkin.file(base))", run)
        text = (JAVA / "Text.java").read_text(encoding="utf-8")
        self.assertIn('pick("Новогодний", "Новорічний", "New Year")', text)
        self.assertIn('pick("Свой манул +", "Свій манул +", "Your manul +")', text)
        self.assertIn("TILCAYO_SKIN_SAVED", text)
        self.assertIn("TILCAYO_SKIN_PICK_FAILED", text)
        settings = (JAVA / "SettingsActivity.java").read_text(encoding="utf-8")
        self.assertIn("PICK_TILCAYO", settings)
        self.assertIn("TilcayoRun.take(this, from)", settings)
        self.assertIn("TilcayoRun.preview(this, id)", settings)
        build = (ROOT / "margyt/build.py").read_text(encoding="utf-8")
        self.assertIn('("gold", "newyear")', build)


if __name__ == "__main__":
    unittest.main()
