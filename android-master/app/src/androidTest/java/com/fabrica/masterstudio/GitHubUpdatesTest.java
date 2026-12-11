package com.fabrica.masterstudio;

import android.test.InstrumentationTestCase;

public class GitHubUpdatesTest extends InstrumentationTestCase {
    public void testOnlyMasterReleaseTagsProduceMonotonicVersionCodes() {
        assertEquals(3000000L, GitHubUpdates.buildFor("genesis-master-v3.0.0"));
        assertTrue(GitHubUpdates.buildFor("genesis-master-v3.1.0") >
            GitHubUpdates.buildFor("genesis-master-v3.0.999"));
        assertEquals(-1L, GitHubUpdates.buildFor("v99.0.0"));
        assertEquals(-1L, GitHubUpdates.buildFor("genesis-master-v3.0.0-rc.1"));
        assertEquals(-1L, GitHubUpdates.buildFor("genesis-master-v3.01.0"));
    }
}
