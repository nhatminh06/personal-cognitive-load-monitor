FROM maven@sha256:e4a7ace3dc0d645ed97f8d9ad0b0d3f0b14fa8d150138f27f116d7105a639b82 AS build
WORKDIR /build
COPY infra/module2/flink/pom.xml .
COPY infra/module2/flink/src src
COPY tests/fixtures /tests/fixtures
RUN MAVEN_OPTS="-Xmx1024m -XX:ActiveProcessorCount=2" mvn -q test package \
    && MAVEN_OPTS="-Xmx1024m -XX:ActiveProcessorCount=2" mvn -q dependency:copy \
    -Dartifact=org.apache.flink:flink-metrics-prometheus:1.20.5 \
    -DoutputDirectory=/build/metrics

FROM flink@sha256:a8c0a2e94f655905ee995dac7b28df30641dbc00f7dee59fe0a8a2331392bab4
USER root
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*
COPY --from=build /build/target/cogniflow-streaming.jar /opt/flink/usrlib/cogniflow-streaming.jar
COPY --from=build /build/metrics/flink-metrics-prometheus-1.20.5.jar /opt/flink/lib/

USER flink
