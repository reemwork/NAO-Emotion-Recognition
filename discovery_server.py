# Responsible: Shahad
# This file helps NAO find the laptop and connect to our system.

import os
import socket
import ipaddress


# ---------- Configuration ----------

PORT = 5008

DISCOVERY_REQUEST = b"MOTIONMATE_DISCOVER"
DISCOVERY_RESPONSE = b"MOTIONMATE_HERE"

NAO_IP = os.environ.get("NAO_IP", "").strip()


# ---------- Discovery Server ----------

def main():

    if not NAO_IP:
        raise RuntimeError("NAO_IP is not configured.")

    try:
        ipaddress.IPv4Address(NAO_IP)

    except ValueError as error:
        raise RuntimeError("Invalid NAO_IP address.") from error

    with socket.socket(
        socket.AF_INET,
        socket.SOCK_DGRAM
    ) as server:

        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):

            server.setsockopt(
                socket.SOL_SOCKET,
                socket.SO_EXCLUSIVEADDRUSE,
                1
            )

        server.bind(("0.0.0.0", PORT))

        print("=" * 40)
        print("motionMate Discovery Server")
        print("Waiting for NAO...")
        print("NAO IP:", NAO_IP)
        print("UDP Port:", PORT)
        print("=" * 40, flush=True)

        try:

            while True:

                message, address = server.recvfrom(1024)

                sender_ip = address[0]

                # Accept discovery requests only
                # from the configured physical NAO.

                if sender_ip != NAO_IP:
                    continue

                if message.strip() != DISCOVERY_REQUEST:
                    continue

                print(
                    "Discovery request from:",
                    address,
                    flush=True
                )

                server.sendto(
                    DISCOVERY_RESPONSE,
                    address
                )

                print(
                    "Discovery response sent.",
                    flush=True
                )

        except KeyboardInterrupt:

            print(
                "\nDiscovery Server stopped.",
                flush=True
            )


if __name__ == "__main__":
    main()