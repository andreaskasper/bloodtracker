FROM ubuntu:24.04 AS build
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates clang curl git lld
RUN git clone -q --depth 1 --branch v0.0.28 https://github.com/anomalyco/blood /opt/blood \
 && sh /opt/blood/tools/install/install.sh --version 0.0.28
ENV PATH="/root/.blood/bin:${PATH}"
WORKDIR /src
COPY . .
RUN blood pkg fetch && blood test && blood build --release -o /bloodtracker

FROM ubuntu:24.04
COPY --from=build /bloodtracker /usr/local/bin/bloodtracker
USER 65534
EXPOSE 6969
ENTRYPOINT ["bloodtracker"]
