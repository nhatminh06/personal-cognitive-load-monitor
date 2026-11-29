package io.cogniflow.streaming;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.PosixFilePermissions;
import java.util.HashMap;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

final class StreamingSecurityTest {
  @TempDir Path temporary;

  private Path protectedText(String name, String value) throws Exception {
    Path path = temporary.resolve(name);
    Files.writeString(path, value, StandardCharsets.UTF_8);
    Files.setPosixFilePermissions(path, PosixFilePermissions.fromString("rw-------"));
    return path;
  }

  private void keytool(String... arguments) throws Exception {
    String[] command = new String[arguments.length + 1];
    command[0] = Path.of(System.getProperty("java.home"), "bin", "keytool").toString();
    System.arraycopy(arguments, 0, command, 1, arguments.length);
    Process process = new ProcessBuilder(command).redirectErrorStream(true).start();
    if (process.waitFor() != 0) throw new AssertionError("synthetic keytool fixture failed");
  }

  private Map<String, String> tlsFixture() throws Exception {
    Path identity = temporary.resolve("client.p12");
    String password = "synthetic-only-passphrase";
    keytool("-genkeypair", "-alias", "client", "-keyalg", "RSA", "-keysize", "2048",
        "-keystore", identity.toString(), "-storetype", "PKCS12", "-storepass", password,
        "-keypass", password, "-dname", "CN=localhost", "-validity", "1",
        "-ext", "bc=ca:true", "-noprompt");
    Files.setPosixFilePermissions(identity, PosixFilePermissions.fromString("rw-------"));
    Path ca = temporary.resolve("ca.pem");
    keytool("-exportcert", "-rfc", "-alias", "client", "-keystore", identity.toString(),
        "-storetype", "PKCS12", "-storepass", password, "-file", ca.toString());
    Files.setPosixFilePermissions(ca, PosixFilePermissions.fromString("rw-------"));
    return new HashMap<>(Map.of(
        "KAFKA_SECURITY_MODE", "SSL", "KAFKA_BOOTSTRAP_SERVERS", "broker.example:9093",
        "KAFKA_TLS_TRUSTSTORE_FILE", identity.toString(),
        "KAFKA_TLS_TRUSTSTORE_PASSWORD_FILE", protectedText("trust.pass", password).toString(),
        "KAFKA_TLS_KEYSTORE_FILE", identity.toString(),
        "KAFKA_TLS_KEYSTORE_PASSWORD_FILE", protectedText("key.pass", password).toString(),
        "REDIS_SECURITY_MODE", "TLS", "REDIS_HOST", "redis.example", "REDIS_PORT", "6380",
        "REDIS_USERNAME_FILE", protectedText("redis.user", "features-writer").toString()));
  }

  @Test void plaintextRequiresExplicitLocalModeAndRejectsDowngrade() throws Exception {
    Map<String, String> settings = new HashMap<>(Map.of(
        "COGNIFLOW_LOCAL_DEV", "true", "KAFKA_SECURITY_MODE", "LOCAL_PLAINTEXT",
        "KAFKA_BOOTSTRAP_SERVERS", "kafka:9092"));
    assertEquals("PLAINTEXT", StreamingSecurity.kafkaProperties(settings).getProperty("security.protocol"));
    settings.remove("COGNIFLOW_LOCAL_DEV");
    assertThrows(IllegalArgumentException.class, () -> StreamingSecurity.kafkaProperties(settings));
    settings.put("COGNIFLOW_LOCAL_DEV", "true");
    settings.put("KAFKA_BOOTSTRAP_SERVERS", "broker.example:9092");
    assertThrows(IllegalArgumentException.class, () -> StreamingSecurity.kafkaProperties(settings));
    settings.put("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092");
    settings.put("KAFKA_TLS_TRUSTSTORE_FILE", "ignored.p12");
    assertThrows(IllegalArgumentException.class, () -> StreamingSecurity.kafkaProperties(settings));
    settings.remove("KAFKA_TLS_TRUSTSTORE_FILE");
    settings.put("KAFKA_SASL_PASSWORD", "ignored");
    assertThrows(IllegalArgumentException.class, () -> StreamingSecurity.kafkaProperties(settings));
    settings.remove("KAFKA_SASL_PASSWORD");
    settings.put("KAFKA_SECURITY_MODE", "UNKNOWN");
    assertThrows(IllegalArgumentException.class, () -> StreamingSecurity.kafkaProperties(settings));
  }

  @Test void kafkaTlsRequiresProtectedUsableIdentityAndVerifiedHostname() throws Exception {
    Map<String, String> settings = tlsFixture();
    var properties = StreamingSecurity.kafkaProperties(settings);
    assertEquals("SSL", properties.getProperty("security.protocol"));
    assertEquals("https", properties.getProperty("ssl.endpoint.identification.algorithm"));
    assertEquals("PKCS12", properties.getProperty("ssl.keystore.type"));
    settings.put("KAFKA_TLS_KEYSTORE_PASSWORD_FILE", protectedText("wrong.pass", "wrong-secret").toString());
    IllegalArgumentException wrong = assertThrows(IllegalArgumentException.class,
        () -> StreamingSecurity.kafkaProperties(settings));
    assertFalse(wrong.getMessage().contains("wrong-secret"));
    settings.remove("KAFKA_TLS_TRUSTSTORE_FILE");
    assertThrows(IllegalArgumentException.class, () -> StreamingSecurity.kafkaProperties(settings));
    settings.put("KAFKA_TLS_TRUSTSTORE_FILE", temporary.resolve("client.p12").toString());
    Files.setPosixFilePermissions(temporary.resolve("client.p12"),
        PosixFilePermissions.fromString("rw-r--r--"));
    assertThrows(IllegalArgumentException.class, () -> StreamingSecurity.kafkaProperties(settings));
  }

  @Test void redisTlsRequiresCaAndProtectedAclCredentials() throws Exception {
    Map<String, String> settings = tlsFixture();
    settings.put("REDIS_PASSWORD_FILE", protectedText("redis.pass", "synthetic-redis-password").toString());
    settings.put("REDIS_TLS_CA_FILE", temporary.resolve("ca.pem").toString());
    assertEquals("HTTPS", StreamingSecurity.verifiedRedisParameters().getEndpointIdentificationAlgorithm());
    assertTrue(StreamingSecurity.redisTlsContext(settings).getSocketFactory() != null);
    Files.writeString(temporary.resolve("ca.pem"), "invalid certificate");
    assertThrows(IllegalArgumentException.class, () -> StreamingSecurity.redisTlsContext(settings));
    settings.remove("REDIS_PASSWORD_FILE");
    assertThrows(IllegalArgumentException.class, () -> StreamingSecurity.redisClient(settings));
    settings.put("REDIS_SECURITY_MODE", "LOCAL_PLAINTEXT");
    assertThrows(IllegalArgumentException.class, () -> StreamingSecurity.redisClient(settings));
  }
}
