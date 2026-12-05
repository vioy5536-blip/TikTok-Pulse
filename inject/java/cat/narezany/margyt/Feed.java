package cat.narezany.margyt;

import android.content.SharedPreferences;

import com.ss.android.ugc.aweme.feed.model.Aweme;
import com.ss.android.ugc.aweme.feed.model.FeedItemList;

import java.util.ArrayList;
import java.util.List;

/**
 * The advertisements, taken out of the page before anything sees it.
 *
 * TikTok's feed arrives as a `FeedItemList`, and every post in it says for
 * itself whether it is an advertisement -- `Aweme.isAd()`, a real name in a
 * real model. So the ads are dropped where the page is read rather than hidden
 * on each screen that might draw one: `FeedItemList.getItems()` is rewritten
 * to come through here, and what comes back is the same list without them.
 *
 * Answering `isAd()` with false instead would be the wrong lever. The post
 * would still be in the feed; it would simply stop being labelled as an
 * advertisement, which is worse than leaving it alone.
 *
 * Whatever cannot be understood is passed through untouched. A feed with no
 * ads is a preference; a feed that does not load is a broken app.
 */
public final class Feed {

    private Feed() {}

    /** Diagnostic switch for a profiling build; a release stays quiet. */
    private static final boolean TRACE = false;

    static void reloadSettings(){cached=null;}
    public static final String KEY = "hide_ads";
    public static final String KEY_LIVE = "hide_live";
    public static final String KEY_PHOTOS = "hide_photos";
    public static final String KEY_STORIES="hide_stories",KEY_SUGGESTIONS="hide_suggestions";

    private static volatile Boolean cached;

    public static boolean isEnabled() {
        // 2.2.2: adverts are always hidden, and that is no longer a switch
        return true;
    }

    public static void setEnabled(boolean enabled) {
        cached = enabled;
        SharedPreferences prefs = prefs();
        if (prefs != null) prefs.edit().putBoolean(KEY, enabled).apply();
    }

    // --------------------------------------------- what else to leave out

    public static boolean hides(String key) {
        // 2.2.2: hiding the suggestion cards is gone; whoever had it on gets them back
        if (KEY_SUGGESTIONS.equals(key)) return false;
        SharedPreferences prefs = prefs();
        return prefs != null && prefs.getBoolean(key, false);
    }

    public static void setHides(String key, boolean on) {
        SharedPreferences prefs = prefs();
        if (prefs != null) prefs.edit().putBoolean(key, on).apply();
    }

    /** TikTok's own number for a live room in the feed. */
    private static final int LIVE = 101;

    private static boolean isLive(Aweme post) {
        try {
            if (post.getAwemeType() == LIVE) return true;
            if (post.getLiveId() != 0) return true;
            return post.getRoomFeedCellStruct() != null;
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean isPhotos(Aweme post) {
        try {
            return post.getPhotoModeImageInfo() != null;
        } catch (Throwable ignored) {
            return false;
        }
    }

    /**
     * Your own post, which is never hidden from you.
     *
     * These filters are for recommendations, but every list of posts goes
     * through the same place, including your own profile. Turn off photo
     * posts and your own vanish from your own page.
     *
     * The author id is read defensively: a model that moved the getter, or a
     * profile list that fills it later, used to make `mine` answer no and the
     * date/photo filters then took the account's own videos off its page.
     * When the id is missing the author's handle is compared with the one
     * TikTok has already told us for this account.
     */
    private static boolean mine(Aweme post) {
        String author = "";
        boolean result = false;
        try {
            try {
                author = post.getAuthorUid();
            } catch (Throwable ignored) {
            }
            Object model = null;
            if (author == null || author.length() == 0) {
                model = NativeRead.get(post, "getAuthor");
                author = NativeRead.uid(model);
                if (author.length() == 0) {
                    author = NativeRead.string(NativeRead.get(model, "getSecUid"));
                }
            }
            if (author != null && author.length() > 0) {
                String me = Account.id();
                if (author.equals(me) || author.equals(Account.liveId())
                        || author.equals(Account.secId())) {
                    result = true;
                } else {
                    // The numeric id was not the one this phone knows, but the
                    // handle may still be: profiles and feeds can carry one
                    // and not the other.
                    if (model == null) model = NativeRead.get(post, "getAuthor");
                    String handle = NativeRead.string(NativeRead.get(model, "getUniqueId")).trim();
                    String ownHandle = Account.profileHandle();
                    result = handle.length() > 0 && ownHandle != null
                            && handle.equalsIgnoreCase(ownHandle.trim());
                }
            }
        } catch (Throwable ignored) {
            result = false;
        }
        if (TRACE) {
            System.out.println("PulseFeed mine author=" + author
                    + " me=" + Account.id() + " live=" + Account.liveId()
                    + " handle=" + Account.profileHandle() + " -> " + result);
        }
        return result;
    }

    /** Made outside the dates the person chose; their own posts and live rooms stay. */
    private static boolean outOfDates(Aweme post) {
        try {
            if (mine(post) || isLive(post) || advert(post)) return false;
            return FeedDates.leavesOut(NativeRead.number(NativeRead.get(post, "getCreateTime")));
        } catch (Throwable ignored) {
            return false;
        }
    }

    /** Whether this post is one the person asked not to see. */
    private static boolean unwanted(Object item, boolean ads, boolean live, boolean photos) {
        if (!(item instanceof Aweme)) return false;
        Aweme post = (Aweme) item;
        if (mine(post)) return false;
        try {
            if (ads && advert(post)) return true;
            boolean room = isLive(post);
            if (live && room) return true;
            if (room) return false;   // a room is neither a photo nor a video
            if (photos && isPhotos(post)) return true;
            if (Tags.blocks(post)) return true;
        } catch (Throwable ignored) {
        }
        return false;
    }

    /** isAd() in 47.2.41 also requires awemeRawAd != null. The server's explicit
     * _isAd flag must still exclude an ad while its payload is missing/loading.
     * A raw-ad payload alone is deliberately insufficient for organic posts. */
    static boolean advert(Object post){
        if(!(post instanceof Aweme))return false;
        return ((Aweme)post).isAd() || Boolean.TRUE.equals(NativeRead.field(post,"_isAd"));
    }
    /** Native getter/ingress hook: does not run plugins or other feed preferences twice. */
    public static List withoutAds(List items){
        if(items==null || !isEnabled())return items;
        ArrayList kept=null;
        for(int i=0;i<items.size();i++){
            Object item=items.get(i);
            Object post=item instanceof Aweme?item:NativeRead.get(item,"getAweme");
            boolean card=!(item instanceof Aweme) && (NativeRead.get(item,"getPreciseAd")!=null || NativeRead.get(item,"getAiAdCard")!=null);
            if(advert(post) || card){if(kept==null){kept=new ArrayList(items.size());kept.addAll(items.subList(0,i));}}
            else if(kept!=null)kept.add(item);
        }
        return kept==null?items:kept;
    }
    public static List searchItems(com.ss.android.ugc.aweme.search.pages.result.topsearch.core.model.SearchMixFeedList page){
        if(page==null)return null;
        List given=page.mItems,kept=withoutAds(given);
        // Some people search and are told at once that nothing was found. Whether TikTok
        // had nothing to show or the mod took it all away is the first thing to know.
        int had=given==null?-1:given.size(),left=kept==null?-1:kept.size();
        if(had<=0||left!=had)Diary.note("search: a page of "+(had<0?"nothing at all":had+" from TikTok")+(left!=had?", "+left+" after the mod":""));
        return kept;
    }
    public static List rawItems(FeedItemList page){return page==null?null:withoutAds(page.items);}

    private static SharedPreferences prefs() {
        try {
            android.content.Context context = Margy.context();
            if (context == null) return null;
            return context.getSharedPreferences(Margy.PREFS, android.content.Context.MODE_PRIVATE);
        } catch (Throwable ignored) {
            return null;
        }
    }

    /** A social repost card is not a suggested-account card. Preserve its native data. */
    static boolean socialRepost(Object post){return NativeRead.get(post,"getUpvoteReason")!=null || NativeRead.get(post,"getUpvoteInfo")!=null || NativeRead.get(post,"getUpvotePreload")!=null;}
    static boolean suggestion(Object post){
        if(NativeRead.number(NativeRead.get(post,"getRecommendCardType"))<=0)return false;
        if(socialRepost(post))return false;
        return true;
    }

    /** How many have been dropped since the process started, for the diary. */
    private static int dropped;
    private static long reportedAt;

    // ------------------------------------------------ where the call lands

    /**
     * Every `FeedItemList.getItems()` in TikTok's bytecode comes here first.
     *
     * The list is only rebuilt when there is something to leave out -- the
     * ordinary page comes back as the very object the app asked for, which
     * keeps this out of the way of everything that reads a feed and is not
     * looking for advertisements.
     */
    public static List getItems(FeedItemList page) {
        if (page == null) return null;
        long probe = Probe.start();
        try {
            List given = page.getItems();
            if (given == null || given.isEmpty()) {
                // An account with no videos is an empty page, not a broken
                // one. Native callers otherwise treat a missing list as the
                // "something went wrong" state and never show the empty grid.
                if (TRACE) {
                    System.out.println("PulseFeed getItems empty had="
                            + (given == null ? -1 : 0));
                }
                return java.util.Collections.emptyList();
            }
            List out = without(given);
            if (TRACE) {
                System.out.println("PulseFeed getItems had=" + given.size()
                        + " left=" + (out == null ? -1 : out.size()));
            }
            return out;
        } catch (Throwable error) {
            if (TRACE) System.out.println("PulseFeed getItems error=" + error);
            Diary.note("feed: post list left alone, " + error);
            return java.util.Collections.emptyList();
        } finally {
            Probe.stop(Probe.FEED, probe);
        }
    }

    /** A page of posts without the ones nobody asked to see. */
    private static List without(List items) {
        if (items == null) return items;
        boolean ads=isEnabled();SharedPreferences options=prefs();
        boolean live=options!=null && options.getBoolean(KEY_LIVE,false);
        boolean photos=options!=null && options.getBoolean(KEY_PHOTOS,false);
        boolean stories=options!=null && options.getBoolean(KEY_STORIES,false);
        boolean suggestions=options!=null && options.getBoolean(KEY_SUGGESTIONS,false);
        boolean authors=!FeedBlacklist.items().isEmpty() || !FeedBlacklist.cards().isEmpty();
        // a hashtag somebody blocked is a reason to look at the page too
        boolean others=!Tags.all().isEmpty();
        boolean dated=FeedDates.active();
        if (TRACE) {
            System.out.println("PulseFeed without in=" + (items == null ? -1 : items.size())
                    + " ads=" + ads + " live=" + live + " photos=" + photos
                    + " stories=" + stories + " suggestions=" + suggestions
                    + " authors=" + authors + " tags=" + others + " dated=" + dated);
        }
        if (!ads && !live && !photos && !stories && !suggestions && !authors && !others && !dated) {
            return Plugins.feed(items);
        }
        try {
            int out=0,index=0;
            List kept=null;
            for(Object item:items) {
                boolean extra=item instanceof Aweme && ((stories && !socialRepost(item) && Boolean.TRUE.equals(NativeRead.get(item,"getIsTikTokStory")))
                        || (suggestions && suggestion(item))
                        || (authors && FeedBlacklist.hides(item))
                        || (dated && outOfDates((Aweme)item)));
                if(extra || unwanted(item,ads,live,photos)) {
                    if(kept==null){kept=new ArrayList(items.size());kept.addAll(items.subList(0,index));}
                    out++;
                } else if(kept!=null)kept.add(item);
                index++;
            }
            if(kept==null)return Plugins.feed(items);
            if (TRACE) {
                System.out.println("PulseFeed without out=" + kept.size()
                        + " dropped=" + out);
            }
            synchronized(Feed.class) {
                dropped+=out;long now=System.currentTimeMillis();
                if(now-reportedAt>=1000L){reportedAt=now;Diary.note("feed: " + out + " left out, " + dropped + " so far");}
            }
            return Plugins.feed(kept);
        } catch (Throwable error) {
            Diary.note("feed: leaving the page alone, " + error);
            return items;
        }
    }
}
