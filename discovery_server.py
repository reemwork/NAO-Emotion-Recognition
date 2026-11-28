import socket


PORT = 5008

server = socket.socket(
    socket.AF_INET,
    socket.SOCK_DGRAM
)

server.setsockopt(
    socket.SOL_SOCKET,
    socket.SO_REUSEADDR,
    1
)

server.bind(
    ("0.0.0.0", PORT)
)


print("=" * 40)
print("motionMate Discovery Server")
print("Waiting for NAO...")
print("UDP Port:", PORT)
print("=" * 40)


while True:

    try:

        message, address = server.recvfrom(1024)

        message = message.decode(
            "utf-8"
        ).strip()


        print(
            "Discovery request from:",
            address
        )


        if message == "MOTIONMATE_DISCOVER":

            server.sendto(
                b"MOTIONMATE_HERE",
                address
            )

            print(
                "Discovery response sent."
            )


    except Exception as error:

        print(
            "Discovery error:",
            error
        )