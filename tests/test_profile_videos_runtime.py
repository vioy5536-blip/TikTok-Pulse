"""The profile's own videos survive the feed filters, including model fallbacks."""
import pathlib, shutil, subprocess, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
STUBS = {
    'android/content/Context.java': 'package android.content;public class Context{public static int MODE_PRIVATE=0;public SharedPreferences getSharedPreferences(String n,int m){return null;}}',
    'android/content/SharedPreferences.java': 'package android.content;public interface SharedPreferences{boolean getBoolean(String k,boolean d);Editor edit();interface Editor{Editor putBoolean(String k,boolean v);void apply();}}',
    'com/ss/android/ugc/aweme/feed/model/FeedItemList.java': 'package com.ss.android.ugc.aweme.feed.model;public class FeedItemList{public java.util.List items;public java.util.List getItems(){return items;}}',
    'com/ss/android/ugc/aweme/search/pages/result/topsearch/core/model/SearchMixFeedList.java': 'package com.ss.android.ugc.aweme.search.pages.result.topsearch.core.model;public class SearchMixFeedList{public java.util.List mItems;}',
    'cat/narezany/margyt/Account.java': 'package cat.narezany.margyt;class Account{static String id(){return "me";}static String liveId(){return "live";}static String secId(){return "sec";}static String profileHandle(){return "mehandle";}}',
    'cat/narezany/margyt/Probe.java': 'package cat.narezany.margyt;class Probe{static final int FEED=1,TEXT=2;static long start(){return 0;}static void stop(int w,long s){}}',
    'cat/narezany/margyt/Margy.java': 'package cat.narezany.margyt;class Margy{static String PREFS="margyt";static android.content.Context context(){return null;}}',
    'cat/narezany/margyt/Diary.java': 'package cat.narezany.margyt;class Diary{static void note(String s){}}',
    'cat/narezany/margyt/Plugins.java': 'package cat.narezany.margyt;class Plugins{static java.util.List feed(java.util.List list){return list;}}',
    'cat/narezany/margyt/FeedBlacklist.java': 'package cat.narezany.margyt;class FeedBlacklist{static java.util.Map items(){return java.util.Collections.emptyMap();}static java.util.Map cards(){return java.util.Collections.emptyMap();}static boolean hides(Object o){return false;}}',
    'cat/narezany/margyt/Tags.java': 'package cat.narezany.margyt;class Tags{static java.util.List<String> all(){return java.util.Collections.emptyList();}static boolean blocks(com.ss.android.ugc.aweme.feed.model.Aweme post){return false;}}',
    'cat/narezany/margyt/FeedDates.java': 'package cat.narezany.margyt;class FeedDates{static boolean active(){return true;}static boolean leavesOut(long t){return true;}}',
}
HARNESS = r'''package cat.narezany.margyt;
import com.ss.android.ugc.aweme.feed.model.*;
import java.util.*;
public class ProfileVideoHarness {
    static void check(boolean ok, String what) { if (!ok) throw new AssertionError(what); }
    public static class Author {
        String uid, handle;
        Author(String uid, String handle) { this.uid = uid; this.handle = handle; }
        public String getUid() { return uid; }
        public String getUniqueId() { return handle; }
    }
    public static class OwnPost extends Aweme {
        boolean explode;
        OwnPost(String uid, Author author, boolean explode) { super(uid, author); this.explode = explode; }
        public String getAuthorUid() { if (explode) throw new RuntimeException("moved"); return super.getAuthorUid(); }
    }
    public static void main(String[] args) {
        Author me = new Author("me", "mehandle");
        Aweme own = new Aweme("me", me);
        Aweme fallback = new Aweme("", new Author("me", "mehandle"));
        Aweme handle = new Aweme("other-id", new Author("", "mehandle"));
        Aweme thrown = new OwnPost("", me, true);
        Aweme stranger = new Aweme("someone", new Author("someone", "theirhandle"));
        FeedItemList page = new FeedItemList();
        page.items = new ArrayList(Arrays.asList(own, fallback, handle, thrown, stranger));
        List kept = Feed.getItems(page);
        check(kept.size() == 4, "own videos kept, stranger filtered: " + kept.size());
        check(kept.get(0) == own && kept.get(1) == fallback && kept.get(2) == handle && kept.get(3) == thrown,
              "own videos keep their order");
        check(!kept.contains(stranger), "another account's old video is still filtered");
        System.out.println("profile video checks passed");
    }
}'''
STUBS['com/ss/android/ugc/aweme/feed/model/Aweme.java'] = '''package com.ss.android.ugc.aweme.feed.model;
public class Aweme {
    String authorUid; Object author; boolean ad;
    public Aweme(String uid, Object author) { this.authorUid = uid; this.author = author; }
    public boolean isAd() { return ad; }
    public int getAwemeType() { return 0; }
    public long getLiveId() { return 0; }
    public Object getRoomFeedCellStruct() { return null; }
    public Object getPhotoModeImageInfo() { return null; }
    public String getAuthorUid() { return authorUid; }
    public Object getAuthor() { return author; }
    public long getCreateTime() { return 1; }
}'''
class ProfileVideoRuntimeTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'JDK required')
    def test_own_videos_survive_feed_filters(self):
        with tempfile.TemporaryDirectory() as directory:
            work = pathlib.Path(directory)
            sources = dict(STUBS)
            for name in ('Feed', 'NativeRead'):
                sources['cat/narezany/margyt/' + name + '.java'] = (
                    ROOT / 'inject/java/cat/narezany/margyt' / (name + '.java')).read_text(encoding='utf-8')
            sources['cat/narezany/margyt/ProfileVideoHarness.java'] = HARNESS
            for name, source in sources.items():
                path = work / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source, encoding='utf-8')
            result = subprocess.run(['javac', '-encoding', 'UTF-8', '-source', '8', '-target', '8',
                                     '-d', str(work)] + [str(p) for p in work.rglob('*.java')],
                                    capture_output=True, text=True)
            self.assertEqual(0, result.returncode, result.stderr)
            result = subprocess.run(['java', '-cp', str(work), 'cat.narezany.margyt.ProfileVideoHarness'],
                                    capture_output=True, text=True)
            self.assertEqual(0, result.returncode, result.stderr)

if __name__ == '__main__':
    unittest.main()
