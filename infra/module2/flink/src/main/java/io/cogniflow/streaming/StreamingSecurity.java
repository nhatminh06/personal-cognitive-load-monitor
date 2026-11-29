package io.cogniflow.streaming;

import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.PosixFilePermission;
import java.security.KeyStore;
import java.security.cert.Certificate;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.util.Arrays;
import java.util.Map;
import java.util.Properties;
import java.util.Set;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLParameters;
import javax.net.ssl.TrustManagerFactory;
import redis.clients.jedis.Jedis;

/** Explicit local or authenticated transport settings shared by every Flink client. */
final class StreamingSecurity {
  private StreamingSecurity() {}

  static String required(Map<String, String> env, String name) {
    String value = env.get(name);
    if (value == null || value.isBlank()) throw new IllegalArgumentException("missing " + name);
    return value;
  }

  static Path protectedFile(Map<String, String> env, String name) throws Exception {
    Path path = Path.of(required(env, name));
    if (!Files.isRegularFile(path) || !Files.isReadable(path) || Files.size(path) == 0)
      throw new IllegalArgumentException("invalid " + name);
    Set<PosixFilePermission> permissions = Files.getPosixFilePermissions(path);
    if (permissions.contains(PosixFilePermission.OTHERS_READ)
        || permissions.contains(PosixFilePermission.OTHERS_WRITE)
        || permissions.contains(PosixFilePermission.OTHERS_EXECUTE)
        || permissions.contains(PosixFilePermission.GROUP_WRITE))
      throw new IllegalArgumentException("unprotected " + name);
    return path;
  }

  static String secret(Map<String, String> env, String name) throws Exception {
    String value = Files.readString(protectedFile(env, name), StandardCharsets.UTF_8).strip();
    if (value.isEmpty() || value.length() > 1024 || value.chars().anyMatch(ch -> ch < 33 || ch > 126))
      throw new IllegalArgumentException("invalid " + name);
    return value;
  }

  static int port(Map<String, String> env, String name) {
    int value = Integer.parseInt(required(env, name));
    if (value < 1 || value > 65535) throw new IllegalArgumentException("invalid " + name);
    return value;
  }

  static boolean local(Map<String, String> env) {
    return "true".equals(env.get("COGNIFLOW_LOCAL_DEV"));
  }

  static boolean localHost(String host, String service) {
    return host.equals("localhost") || host.equals("127.0.0.1") || host.equals(service);
  }

  static void noTlsSettings(Map<String, String> env, String prefix) {
    if (env.keySet().stream().anyMatch(key -> key.startsWith(prefix) && env.get(key) != null
        && !env.get(key).isBlank())) throw new IllegalArgumentException("plaintext downgrade rejected");
  }

  static Properties kafkaProperties(Map<String, String> env) throws Exception {
    String mode = required(env, "KAFKA_SECURITY_MODE");
    String brokers = required(env, "KAFKA_BOOTSTRAP_SERVERS");
    Properties properties = new Properties();
    if (mode.equals("LOCAL_PLAINTEXT")) {
      String host = brokers.split(":", 2)[0];
      if (!local(env) || !localHost(host, "kafka") || brokers.contains(","))
        throw new IllegalArgumentException("plaintext Kafka is local development only");
      noTlsSettings(env, "KAFKA_TLS_");
      noTlsSettings(env, "KAFKA_SASL_");
      properties.setProperty("security.protocol", "PLAINTEXT");
      return properties;
    }
    if (!mode.equals("SSL")) throw new IllegalArgumentException("unsupported Kafka security mode");
    if (local(env)) throw new IllegalArgumentException("SSL mode cannot use local development override");
    noTlsSettings(env, "KAFKA_SASL_");
    Path truststore = protectedFile(env, "KAFKA_TLS_TRUSTSTORE_FILE");
    Path keystore = protectedFile(env, "KAFKA_TLS_KEYSTORE_FILE");
    String trustPassword = secret(env, "KAFKA_TLS_TRUSTSTORE_PASSWORD_FILE");
    String keyPassword = secret(env, "KAFKA_TLS_KEYSTORE_PASSWORD_FILE");
    char[] trustChars = trustPassword.toCharArray();
    char[] keyChars = keyPassword.toCharArray();
    try {
      KeyStore trust = KeyStore.getInstance("PKCS12");
      try (InputStream input = Files.newInputStream(truststore)) { trust.load(input, trustChars); }
      KeyStore identity = KeyStore.getInstance("PKCS12");
      try (InputStream input = Files.newInputStream(keystore)) { identity.load(input, keyChars); }
      boolean hasKey = false;
      for (var aliases = identity.aliases(); aliases.hasMoreElements(); ) {
        String alias = aliases.nextElement();
        if (identity.entryInstanceOf(alias, KeyStore.PrivateKeyEntry.class)) {
          hasKey = identity.getKey(alias, keyChars) != null;
        }
      }
      if (!trust.aliases().hasMoreElements() || !hasKey)
        throw new IllegalArgumentException("invalid Kafka TLS identity");
    } catch (Exception error) {
      throw new IllegalArgumentException("invalid Kafka TLS configuration");
    } finally {
      Arrays.fill(trustChars, '\0'); Arrays.fill(keyChars, '\0');
    }
    properties.setProperty("security.protocol", "SSL");
    properties.setProperty("ssl.truststore.type", "PKCS12");
    properties.setProperty("ssl.truststore.location", truststore.toString());
    properties.setProperty("ssl.truststore.password", trustPassword);
    properties.setProperty("ssl.keystore.type", "PKCS12");
    properties.setProperty("ssl.keystore.location", keystore.toString());
    properties.setProperty("ssl.keystore.password", keyPassword);
    properties.setProperty("ssl.key.password", keyPassword);
    properties.setProperty("ssl.endpoint.identification.algorithm", "https");
    return properties;
  }

  static Jedis redisClient(Map<String, String> env) throws Exception {
    String mode = required(env, "REDIS_SECURITY_MODE");
    String host = required(env, "REDIS_HOST");
    int port = port(env, "REDIS_PORT");
    Jedis client;
    if (mode.equals("LOCAL_PLAINTEXT")) {
      if (!local(env) || !localHost(host, "redis"))
        throw new IllegalArgumentException("plaintext Redis is local development only");
      noTlsSettings(env, "REDIS_TLS_");
      if (env.containsKey("REDIS_USERNAME_FILE") || env.containsKey("REDIS_PASSWORD_FILE"))
        throw new IllegalArgumentException("plaintext Redis credential downgrade rejected");
      client = new Jedis(host, port);
      try {
        client.auth(required(env, "REDIS_PASSWORD"));
        client.ping();
        return client;
      } catch (Exception error) {
        client.close();
        throw new IllegalStateException("Redis connection rejected");
      }
    }
    if (!mode.equals("TLS")) throw new IllegalArgumentException("unsupported Redis security mode");
    if (local(env) || env.containsKey("REDIS_PASSWORD"))
      throw new IllegalArgumentException("Redis TLS credential downgrade rejected");
    String username = secret(env, "REDIS_USERNAME_FILE");
    String password = secret(env, "REDIS_PASSWORD_FILE");
    SSLContext context = redisTlsContext(env);
    client = new Jedis(host, port, true, context.getSocketFactory(), verifiedRedisParameters(),
                       null);
    try {
      client.auth(username, password);
      client.ping();
      return client;
    } catch (Exception error) {
      client.close();
      throw new IllegalStateException("Redis connection rejected");
    }
  }

  static SSLParameters verifiedRedisParameters() {
    SSLParameters parameters = new SSLParameters();
    parameters.setEndpointIdentificationAlgorithm("HTTPS");
    return parameters;
  }

  static SSLContext redisTlsContext(Map<String, String> env) throws Exception {
    Path ca = protectedFile(env, "REDIS_TLS_CA_FILE");
    try (InputStream input = Files.newInputStream(ca)) {
      Certificate certificate = CertificateFactory.getInstance("X.509").generateCertificate(input);
      if (!(certificate instanceof X509Certificate x509) || x509.getBasicConstraints() < 0)
        throw new IllegalArgumentException("invalid Redis CA");
      x509.checkValidity();
      KeyStore trust = KeyStore.getInstance("PKCS12");
      trust.load(null, null);
      trust.setCertificateEntry("redis-ca", certificate);
      TrustManagerFactory managers = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
      managers.init(trust);
      SSLContext context = SSLContext.getInstance("TLS");
      context.init(null, managers.getTrustManagers(), null);
      return context;
    } catch (Exception error) {
      throw new IllegalArgumentException("invalid Redis TLS configuration");
    }
  }
}
