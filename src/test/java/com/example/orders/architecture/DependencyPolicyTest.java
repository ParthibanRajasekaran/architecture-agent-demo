package com.example.orders.architecture;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.tngtech.archunit.core.domain.JavaClasses;
import com.tngtech.archunit.core.importer.ClassFileImporter;
import com.tngtech.archunit.core.importer.ImportOption;
import com.tngtech.archunit.lang.ArchRule;
import com.tngtech.archunit.lang.EvaluationResult;
import org.junit.jupiter.api.DynamicTest;
import org.junit.jupiter.api.TestFactory;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

import static com.tngtech.archunit.lang.syntax.ArchRuleDefinition.classes;
import static com.tngtech.archunit.lang.syntax.ArchRuleDefinition.noClasses;
import static org.junit.jupiter.api.Assertions.fail;

/**
 * Turns architecture/dependency-policy.json into ArchUnit rules.
 *
 * The policy file is the single source of truth: the ADR explains the decision,
 * the JSON makes it machine readable, and this test evaluates it against the
 * compiled bytecode. It also writes target/harness/architecture-report.json so the
 * harness can hand structured, actionable feedback back to the agent.
 */
class DependencyPolicyTest {

    private static final Path POLICY = Path.of("architecture", "dependency-policy.json");
    private static final Path REPORT = Path.of("target", "harness", "architecture-report.json");
    private static final ObjectMapper JSON = new ObjectMapper();

    @TestFactory
    List<DynamicTest> dependencyPolicy() throws IOException {
        JsonNode policy = JSON.readTree(POLICY.toFile());
        JsonNode layers = policy.get("layers");
        // Import every compiled production class, not just the base package, so code
        // moved anywhere outside the declared layers is still seen.
        JavaClasses classes = new ClassFileImporter()
                .withImportOption(ImportOption.Predefined.DO_NOT_INCLUDE_TESTS)
                .withImportOption(ImportOption.Predefined.DO_NOT_INCLUDE_JARS)
                .importPath(Path.of("target", "classes"));

        ObjectNode report = JSON.createObjectNode();
        report.put("policyVersion", policy.get("policyVersion").asText());
        ArrayNode results = report.putArray("rules");
        List<DynamicTest> tests = new ArrayList<>();

        for (JsonNode rule : policy.get("rules")) {
            if (!"deny".equals(rule.get("effect").asText())) {
                continue;
            }
            String id = rule.get("id").asText();
            String from = layers.get(rule.get("from").asText()).asText();
            String to = layers.get(rule.get("to").asText()).asText();

            ArchRule archRule = noClasses().that().resideInAPackage(from)
                    .should().dependOnClassesThat().resideInAPackage(to)
                    .because(id + ": " + rule.get("summary").asText())
                    .allowEmptyShould(true);

            addResult(results, tests, rule, rule.get("from").asText(), rule.get("to").asText(),
                    archRule.evaluate(classes));
        }

        // Deny rules only bind classes inside the named packages. Without this check an
        // agent could escape ADR-007 by moving the controller to an undeclared package.
        JsonNode coverage = policy.get("layerCoverage");
        if (coverage != null) {
            List<String> packages = new ArrayList<>();
            layers.fields().forEachRemaining(e -> packages.add(e.getValue().asText()));
            ArchRule rule = classes().should().resideInAnyPackage(packages.toArray(String[]::new))
                    .because(coverage.get("summary").asText());
            addResult(results, tests, coverage, "all", "declared layers", rule.evaluate(classes));
        }

        Files.createDirectories(REPORT.getParent());
        JSON.writerWithDefaultPrettyPrinter().writeValue(REPORT.toFile(), report);
        return tests;
    }

    private static void addResult(ArrayNode results, List<DynamicTest> tests, JsonNode rule,
                                  String from, String to, EvaluationResult result) {
        String id = rule.get("id").asText();
        String remediation = rule.get("remediation").asText();
        List<String> violations = result.getFailureReport().getDetails();

        ObjectNode entry = results.addObject();
        entry.put("id", id);
        entry.put("adr", rule.get("adr").asText());
        entry.put("from", from);
        entry.put("to", to);
        entry.put("result", violations.isEmpty() ? "PASS" : "FAIL");
        entry.put("remediation", remediation);
        ArrayNode details = entry.putArray("violations");
        violations.forEach(details::add);

        tests.add(DynamicTest.dynamicTest(id + " " + from + " -> " + to, () -> {
            if (!violations.isEmpty()) {
                fail(id + " violated (" + violations.size() + " findings). " + remediation + "\n"
                        + String.join("\n", violations));
            }
        }));
    }
}
