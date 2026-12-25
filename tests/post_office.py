"""A mail server for the tests. It runs on this computer and keeps what it gets, so no email leaves."""

import email
import email.policy
import socketserver
import threading


class PostOffice(socketserver.ThreadingTCPServer):
    allow_reuse_address, daemon_threads = True, True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Clerk)
        self.said, self.letters, self.refuse = [], [], False
        self.port = self.server_address[1]

    def __enter__(self):
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        return self

    def __exit__(self, *_):
        self.shutdown()
        self.server_close()


class _Clerk(socketserver.StreamRequestHandler):
    def handle(self):
        def say(line):
            self.wfile.write(line.encode() + b"\r\n")
        say("220 post.test")
        while line := self.rfile.readline().decode().rstrip("\r\n"):
            self.server.said.append(line)
            word = line.split()[0].upper()
            if word == "EHLO":
                say("250-post.test\r\n250 AUTH PLAIN")  # in one piece, or the client waits for the second line
            elif word == "AUTH":
                say("235 welcome")
            elif word == "RCPT" and self.server.refuse:
                say("550 no such mailbox")
            elif word == "DATA":
                say("354 go on")
                letter = b""
                while (part := self.rfile.readline()) != b".\r\n":
                    letter += part.removeprefix(b".") if part.startswith(b"..") else part
                self.server.letters.append(email.message_from_bytes(letter, policy=email.policy.default))
                say("250 taken")
            elif word == "QUIT":
                say("221 bye")
                return
            else:
                say("250 ok")
