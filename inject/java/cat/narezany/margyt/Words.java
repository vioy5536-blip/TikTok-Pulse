package cat.narezany.margyt;

/**
 * The fork's visible name in lines that were written for the base.
 *
 * Badges and frames are served by the badge service, which is not part of this
 * apk. A phone that still talks to the service inherited from MargyT keeps
 * getting rows that say "MargyT" there, even after the repository's own seed
 * data has moved to TikTok Pulse. The old words are replaced here, on the way
 * in, so they reach neither a TextView nor the disk cache again. Copy from a
 * service that already says TikTok Pulse is left as it is.
 *
 * Names that are deliberately kept are left alone: Margy Chat, MargyCraft,
 * Margy ID and MargyCode are products of the base and part of its attribution.
 */
final class Words {

    private Words() {}

    private static final String[] KEEP = {
            "Margy Chat", "MargyChat", "MargyCraft", "Margy ID", "MargyID", "MargyCode"};

    static String of(String text) {
        if (text == null || text.length() == 0) return text == null ? "" : text;
        String out = text.replace("Margy и MargyT", Brand.NAME)
                .replace("Margy і MargyT", Brand.NAME)
                .replace("Margy and MargyT", Brand.NAME);
        String[] guards = new String[KEEP.length];
        for (int i = 0; i < KEEP.length; i++) {
            guards[i] = "\u0001" + i + "\u0001";
            out = out.replace(KEEP[i], guards[i]);
        }
        out = out.replace("MargyT", Brand.NAME)
                .replace("Margy", Brand.NAME)
                .replace("маргиТ", Brand.NAME)
                .replace("МаргиТ", Brand.NAME)
                .replace("маргит", Brand.NAME)
                .replace("Маргит", Brand.NAME);
        for (int i = 0; i < KEEP.length; i++) out = out.replace(guards[i], KEEP[i]);
        return out;
    }
}
