package dev.deskpilot.remote;

import android.content.*;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.*;
import java.util.UUID;

public final class ImageProvider extends ContentProvider {
    static final String AUTHORITY = "dev.deskpilot.remote.images";

    static Uri save(Context context, byte[] bytes) throws IOException {
        File dir = new File(context.getCacheDir(), "clips");
        if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException("Image storage unavailable");
        File[] files = dir.listFiles();
        if (files != null) {
            java.util.Arrays.sort(files, (a, b) -> Long.compare(b.lastModified(), a.lastModified()));
            for (int i = 2; i < files.length; i++) files[i].delete();
        }
        File file = new File(dir, UUID.randomUUID() + ".png");
        try (FileOutputStream out = new FileOutputStream(file)) { out.write(bytes); }
        return new Uri.Builder().scheme("content").authority(AUTHORITY).appendPath(file.getName()).build();
    }

    private File file(Uri uri) {
        String name = uri.getLastPathSegment();
        if (name == null || !name.matches("[a-f0-9-]{36}\\.png")) throw new IllegalArgumentException();
        return new File(new File(getContext().getCacheDir(), "clips"), name);
    }

    public boolean onCreate() { return true; }
    public String getType(Uri uri) { return "image/png"; }

    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        if (!"r".equals(mode)) throw new FileNotFoundException();
        return ParcelFileDescriptor.open(file(uri), ParcelFileDescriptor.MODE_READ_ONLY);
    }

    public Cursor query(Uri uri, String[] columns, String selection, String[] args, String sort) {
        File file = file(uri);
        if (columns == null) columns = new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
        MatrixCursor cursor = new MatrixCursor(columns);
        MatrixCursor.RowBuilder row = cursor.newRow();
        for (String name : columns) {
            if (OpenableColumns.DISPLAY_NAME.equals(name)) row.add(file.getName());
            else if (OpenableColumns.SIZE.equals(name)) row.add(file.length());
            else row.add(null);
        }
        return cursor;
    }

    public Uri insert(Uri uri, ContentValues values) { throw new UnsupportedOperationException(); }
    public int delete(Uri uri, String where, String[] args) { throw new UnsupportedOperationException(); }
    public int update(Uri uri, ContentValues values, String where, String[] args) {
        throw new UnsupportedOperationException();
    }
}
