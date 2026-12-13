package com.fabrica.genesisnode;

import junit.framework.TestCase;

public class WorkerRoleTest extends TestCase {
    public void testRoleFollowsReportedRam() {
        assertEquals(WorkerRole.IA, WorkerRole.forRamMb(11400));   // Poco 12 GB
        assertEquals(WorkerRole.IA, WorkerRole.forRamMb(7300));    // Realme / OPPO 8 GB
        assertEquals(WorkerRole.VOZ, WorkerRole.forRamMb(5500));   // Xiaomi 6 GB
        assertEquals(WorkerRole.SIMPLE, WorkerRole.forRamMb(3700)); // Lenovo T10 4 GB
    }

    public void testOnlyAiRoleRunsTextModels() {
        assertTrue(WorkerRole.IA.engines.contains("node_text"));
        assertFalse(WorkerRole.VOZ.engines.contains("node_text"));
        assertFalse(WorkerRole.SIMPLE.engines.contains("node_text"));
        assertTrue(WorkerRole.VOZ.engines.contains("node_audio"));
    }
}
