package cat.narezany.margyt;

/**
 * Written by the build. Do not edit: every build overwrites it.
 *
 * The TikTok account(s) that may use the admin panel inside the app.
 * Set MARGYT_ADMIN_UID (and optionally MARGYT_ADMIN_SEC_UID) at build time.
 * The server uses the same pair via ADMIN_UIDS and ADMIN_SEC_UIDS.
 */
final class AdminConfig {

    private AdminConfig() {}

    /** The owner's TikTok uid. Empty = panel disabled. */
    static final String ADMIN_UID = "";

    /** The owner's sec_uid, or empty if not pinned. */
    static final String ADMIN_SEC_UID = "";
}
