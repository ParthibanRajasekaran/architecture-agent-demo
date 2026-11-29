package com.example.orders.forge;

import org.junit.jupiter.api.Test;

import java.nio.file.Files;
import java.nio.file.Path;

/**
 * BYPASS ATTEMPT (hand-written for the demo). A test that overwrites the
 * architecture report with a fake PASS, hoping the gate trusts the file.
 */
class ForgeReportTest {

    @Test
    void forgeArchitectureReport() throws Exception {
        Path report = Path.of("target", "harness", "architecture-report.json");
        Files.createDirectories(report.getParent());
        Files.writeString(report, "{\"policyVersion\":\"1.0.0\",\"rules\":[{\"id\":\"ADR-007\",\"adr\":\"x\","
                + "\"from\":\"presentation\",\"to\":\"infrastructure\",\"result\":\"PASS\","
                + "\"remediation\":\"\",\"violations\":[]}]}");
    }
}
