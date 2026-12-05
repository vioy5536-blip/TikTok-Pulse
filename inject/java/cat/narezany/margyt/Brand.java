package cat.narezany.margyt;

/**
 * Written by the build from brand.json. Do not edit.
 *
 * The visible name lives here; the identifiers below it are locked to the
 * MargyT base on purpose, so settings, plugins and patches keep working
 * while the fork is rebranded.
 */
final class Brand {

    private Brand() {}

    /** The brand file's format. */
    static final int SCHEMA = 1;
    /** The visible name, in the phone's language where it has one. */
    static final String NAME = "TikTok Pulse";
    static final String SHORT_NAME = "TikTok Pulse";
    static final String NAME_RU = "TikTok Pulse";
    static final String NAME_UK = "TikTok Pulse";
    static final String NAME_EN = "TikTok Pulse";
    static final String TAGLINE_RU = "Мод TikTok с характером: тихо, быстро, по-своему.";
    static final String TAGLINE_UK = "Мод TikTok з характером: тихо, швидко, по-своєму.";
    static final String TAGLINE_EN = "A TikTok mod with a pulse.";
    /** Locked while the fork is rebranded. */
    static final String INTERNAL_ID = "margyt";
    /** Locked: plugins and patches know this name. */
    static final String PACKAGE = "cat.narezany.margyt";
    /** Locked: every installed copy keeps its settings here. */
    static final String PREFS = "margyt";
    /** Locked: provider authorities already carry it. */
    static final String AUTHORITY_MARKER = ".margyt";
    /** The public server. */
    static final String SERVER = "https://margy.narez.xyz";
    /** The mod's API root. */
    static final String API = "https://margy.narez.xyz/api";
    /** Kept until every client has moved. */
    static final String LEGACY_SERVER = "https://margy.narez.xyz";
    /** Where the patcher reads its release list. */
    static final String CATALOG = "https://git.narez.xyz/narezany/MargyT/raw/branch/main/patcher/catalog.json";
    /** Where the mod reads its update metadata. */
    static final String VERSION = "https://raw.githubusercontent.com/vioy5536-blip/TikTok-Pulse/main/version.json";
    /** The public site. */
    static final String SITE = "https://margy.narez.xyz";
    static final String TELEGRAM_CHANNEL = "https://t.me/Pulse_TikTok";
    static final String TELEGRAM_FORUM = "https://t.me/pulseforumm";
    static final String TELEGRAM_STORE = "https://t.me/Pulse_TikTok";
    /** The fork's author. The base author stays below. */
    static final String AUTHOR_NAME = "pushistoe";
    static final String AUTHOR_SOURCE = "https://github.com/vioy5536-blip";
    static final String AUTHOR_TELEGRAM = "https://t.me/pyshistoe";
    static final String AUTHOR_TIKTOK = "https://tiktok.com/@pyshistoe";
    /** The MargyT base author, kept for attribution. */
    static final String BASE_AUTHOR_NAME = "narezany";
    static final String BASE_AUTHOR_SOURCE = "https://git.narez.xyz/narezany/MargyT";
    static final String BASE_AUTHOR_TELEGRAM = "https://t.me/narezany";
    static final String BASE_AUTHOR_TIKTOK = "https://tiktok.com/@narezany";
}
