FROM ubuntu:24.04 AS build
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates clang curl git lld
RUN git clone -q --depth 1 --branch v0.0.28 https://github.com/anomalyco/blood /opt/blood \
 && sh /opt/blood/tools/install/install.sh --version 0.0.28
ENV PATH="/root/.blood/bin:${PATH}"
# "generic" runs on any CPU and measured no slower than the default, x86-64-v3.
ARG BLOOD_CPU=generic
COPY src /src
WORKDIR /src
RUN export BLOOD_CPU; blood test && blood build --release --lto full -o /bloodtracker
# The binary needs libc and its loader, nothing else.
RUN mkdir /out && cp /bloodtracker /out/ && cp --parents -L $(ldd /bloodtracker | grep -o '/lib[^ ]*') /out/

FROM scratch
COPY --from=build /out/ /
USER 65534:65534
EXPOSE 6969/tcp 6969/udp
ENTRYPOINT ["/bloodtracker"]
