package com.fabrica.masterstudio;

import android.content.ClipData;
import android.content.Intent;
import android.net.Uri;
import android.test.InstrumentationTestCase;

import java.util.ArrayList;
import java.util.Arrays;

public final class ProductionOrdersTest extends InstrumentationTestCase {
    public void testMultipleSharedItemsDeduplicateAndRejectFileUris() {
        Uri first = Uri.parse("content://gallery/one");
        Uri second = Uri.parse("content://gallery/two");
        Intent intent = new Intent(Intent.ACTION_SEND_MULTIPLE)
            .putParcelableArrayListExtra(Intent.EXTRA_STREAM,
                new ArrayList<>(Arrays.asList(first, second, Uri.parse("file:///private.txt"))));
        intent.setClipData(ClipData.newRawUri("Imagen", first));
        assertEquals(Arrays.asList(first, second), ProductionOrders.documents(intent));
    }
}
