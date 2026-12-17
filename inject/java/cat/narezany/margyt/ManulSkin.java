package cat.narezany.margyt;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;

/**
 * A manul picture picked by the user, kept in the app's own files.
 *
 * A picker's address is read-only and may stop working when the screen is
 * gone, so the picture is copied once into the app's files and read from
 * there afterwards. Nothing is trusted before it is decoded: the copy is made
 * beside the old picture, measured, and only renamed into place when it is
 * really a picture of a sensible size. Anything that goes wrong leaves the
 * previous picture -- or the bundled manul -- where it was.
 */
final class ManulSkin {

    private ManulSkin() {}

    static final long MOST_BYTES = 8L * 1024 * 1024;
    private static final int LEAST_SIDE = 8, MOST_SIDE = 8192;

    static File file(Context context) {
        return new File(context.getFilesDir(), "margyt/tilcayo-custom");
    }

    /** A change of the file has to throw away the picture kept in memory. */
    static long stamp(File file) {
        return file == null || !file.isFile() ? 0L : file.lastModified() ^ file.length();
    }

    /** The picture, or null when there is no usable file. */
    static Bitmap read(File file) {
        if (file == null || !file.isFile()) return null;
        try {
            BitmapFactory.Options bounds = new BitmapFactory.Options();
            bounds.inJustDecodeBounds = true;
            BitmapFactory.decodeFile(file.getAbsolutePath(), bounds);
            if (!sane(bounds.outWidth, bounds.outHeight)) return null;
            BitmapFactory.Options decode = new BitmapFactory.Options();
            decode.inSampleSize = sample(bounds.outWidth, bounds.outHeight);
            Bitmap made = BitmapFactory.decodeFile(file.getAbsolutePath(), decode);
            return made == null || made.isRecycled() ? null : made;
        } catch (Throwable error) {
            Diary.note("tilcayo custom: " + error);
            return null;
        }
    }

    /** Copy the picked picture into place; true only when it was really decoded. */
    static boolean take(Context context, Uri source, File out) {
        if (context == null || source == null || out == null) return false;
        File parent = out.getParentFile();
        if (parent != null) parent.mkdirs();
        File temporary = new File(parent, out.getName() + ".tmp");
        try {
            InputStream in = context.getContentResolver().openInputStream(source);
            if (in == null) return false;
            FileOutputStream sink = new FileOutputStream(temporary);
            try {
                byte[] buffer = new byte[16384];
                long total = 0;
                int read;
                while ((read = in.read(buffer)) > 0) {
                    total += read;
                    if (total > MOST_BYTES) return false;
                    sink.write(buffer, 0, read);
                }
            } finally {
                sink.close();
                in.close();
            }
            BitmapFactory.Options bounds = new BitmapFactory.Options();
            bounds.inJustDecodeBounds = true;
            BitmapFactory.decodeFile(temporary.getAbsolutePath(), bounds);
            if (!sane(bounds.outWidth, bounds.outHeight)) return false;
            BitmapFactory.Options decode = new BitmapFactory.Options();
            decode.inSampleSize = sample(bounds.outWidth, bounds.outHeight);
            Bitmap test = BitmapFactory.decodeFile(temporary.getAbsolutePath(), decode);
            if (test == null || test.isRecycled()) return false;
            if (out.isFile() && !out.delete()) return false;
            return temporary.renameTo(out);
        } catch (Throwable error) {
            Diary.note("tilcayo take: " + error);
            return false;
        } finally {
            if (temporary.isFile()) temporary.delete();
        }
    }

    private static boolean sane(int width, int height) {
        return width >= LEAST_SIDE && height >= LEAST_SIDE && width <= MOST_SIDE && height <= MOST_SIDE;
    }

    private static int sample(int width, int height) {
        int sample = 1;
        while (Math.max(width, height) / (sample * 2) >= 512) sample *= 2;
        return sample;
    }
}
