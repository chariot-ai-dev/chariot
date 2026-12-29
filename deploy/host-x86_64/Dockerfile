# The simulation container: what scripts/run_sim.py builds and runs the locked sources in, on any x86_64 Linux host.
# Pinned: the base by digest, Ubuntu's packages by the state of its archive at one moment, Bazelisk and every Python
# package by hash. Bazel itself is the version of .bazelversion; its toolchains and modules come from MODULE.bazel.lock.
FROM ubuntu:22.04@sha256:f8094bc50f643efc04935a4bc01e4050c7e117cfaefc6653c8215aa876f7762f
ARG SNAPSHOT=20261220T000000Z
ENV DEBIAN_FRONTEND=noninteractive
# The snapshot server speaks only https and the base has no certificates yet: they come first, without checking the
# server's name. apt still checks Ubuntu's signature on every package list, which is what vouches for the packages.
RUN printf 'deb https://snapshot.ubuntu.com/ubuntu/%s %s main universe\n' $SNAPSHOT jammy $SNAPSHOT jammy-updates $SNAPSHOT jammy-security > /etc/apt/sources.list \
 && apt-get -o Acquire::https::Verify-Peer=false update \
 && apt-get -o Acquire::https::Verify-Peer=false install -y --no-install-recommends ca-certificates \
 && apt-get install -y --no-install-recommends build-essential git curl python3 python3-venv python3-dev \
    procps unzip zip xz-utils file \
 && rm -rf /var/lib/apt/lists/*
ADD --checksum=sha256:5a408715e932c0250d28bd84555f12edbf70117de42f9181691c736eacc4a992 \
    https://github.com/bazelbuild/bazelisk/releases/download/v1.29.0/bazelisk-linux-amd64 /usr/local/bin/bazelisk
COPY bazel /usr/local/bin/bazel
COPY sitl-venv.lock /opt/
RUN chmod 755 /usr/local/bin/bazel /usr/local/bin/bazelisk \
 && python3 -m venv /opt/sitl && /opt/sitl/bin/pip install --no-cache-dir --no-deps --require-hashes -r /opt/sitl-venv.lock
# The user has the host user's id, so that files in the shared work directory belong to that user.
ARG UID=1000
RUN useradd -m -u $UID -s /bin/bash sim
USER sim
