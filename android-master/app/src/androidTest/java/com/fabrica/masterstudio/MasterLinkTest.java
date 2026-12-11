package com.fabrica.masterstudio;

import android.content.Context;
import android.content.Intent;
import android.test.InstrumentationTestCase;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;

import com.fabrica.autolink.LanLink;

import java.nio.charset.StandardCharsets;

public class MasterLinkTest extends InstrumentationTestCase {
    public void testFreshInstallStartsDiscoveryWithOnlyConnectButton() {
        Context context = getInstrumentation().getTargetContext();
        assertTrue(context.getSharedPreferences("master_studio", Context.MODE_PRIVATE).edit().clear().commit());
        assertTrue(context.getSharedPreferences("master_autolink", Context.MODE_PRIVATE).edit().clear().commit());
        Intent intent = new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        MainActivity activity = (MainActivity) getInstrumentation().startActivitySync(intent);
        try {
            getInstrumentation().runOnMainSync(() -> {
                View root = activity.findViewById(android.R.id.content);
                assertEquals(0, visibleViews(root, EditText.class));
                assertEquals(1, visibleViews(root, Button.class));
                Button connect = firstButton(root);
                assertNotNull(connect);
                assertEquals("Conectar", connect.getText().toString());
                assertTrue(connect.performClick());
                assertFalse(connect.isEnabled());
                assertEquals(0, visibleViews(root, EditText.class));
            });
        } finally {
            getInstrumentation().runOnMainSync(activity::finish);
        }
    }

    public void testConfirmationCodeMatchesCentralAndCredentialUsesKeystore() throws Exception {
        byte[] secret = LanLink.unhex(String.join("", java.util.Collections.nCopies(32, "11")));
        String pin = String.join("", java.util.Collections.nCopies(32, "22"));
        assertEquals("11549609", MasterLink.confirmationCode(secret, pin));
        byte[] credential = "MASTER test credential".getBytes(StandardCharsets.UTF_8);
        String encrypted = LanLink.seal(credential);
        assertFalse(encrypted.contains("MASTER test credential"));
        assertTrue(java.util.Arrays.equals(credential, LanLink.unseal(encrypted)));
    }

    public void testForgetClearsSavedSessionAndCreatesNewIdentity() throws Exception {
        Context context = getInstrumentation().getTargetContext();
        android.content.SharedPreferences prefs = context.getSharedPreferences("master_autolink", Context.MODE_PRIVATE);
        byte[] old = com.fabrica.autolink.PairingUi.identity(prefs);
        assertTrue(prefs.edit().putString("credential", "old").putString("last_address", "old")
            .putString("pairing_pin", "old").putString("pairing_proof", "old").commit());
        getInstrumentation().runOnMainSync(() -> {
            MasterLink link = new MasterLink(context, (status, searching) -> {});
            try {
                assertTrue(link.hasCredential());
                link.forget();
                assertFalse(link.hasCredential());
                assertNull(link.endpoint());
                assertEquals("", link.token());
                assertTrue(prefs.getAll().isEmpty());
                link.connect();
                assertTrue(link.searching());
            } finally { link.close(); }
        });
        assertFalse(java.util.Arrays.equals(old, com.fabrica.autolink.PairingUi.identity(prefs)));
        assertTrue(prefs.edit().clear().commit());
    }

    private int visibleViews(View view, Class<? extends View> type) {
        if (view.getVisibility() != View.VISIBLE) return 0;
        int count = type.isInstance(view) ? 1 : 0;
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) count += visibleViews(group.getChildAt(i), type);
        }
        return count;
    }

    private Button firstButton(View view) {
        if (view.getVisibility() != View.VISIBLE) return null;
        if (view instanceof Button) return (Button) view;
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                Button found = firstButton(group.getChildAt(i));
                if (found != null) return found;
            }
        }
        return null;
    }
}
