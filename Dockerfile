FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
WORKDIR /workspace

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bash \
        iproute2 \
        iputils-ping \
        lsb-release \
        procps \
        python3 \
        sudo \
        sysstat \
        tcpdump \
        util-linux \
    && rm -rf /var/lib/apt/lists/*

COPY . /workspace
RUN chmod +x /workspace/run_linux_container.sh \
    /workspace/experiments/linux_sanity.sh \
    /workspace/experiments/linux_capture.sh \
    /workspace/labnet/with_profile.sh \
    /workspace/labnet/container_entrypoint.sh

ENTRYPOINT ["bash", "/workspace/labnet/container_entrypoint.sh"]
CMD ["all"]
