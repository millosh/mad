"""One-way virtual outputs on a framing-aware PTY link. No hardware isolation."""
import struct
HEADER=struct.Struct('!HH')

def frame(channel,data):
    if not 0<=channel<4 or not 1<=len(data)<=256:
        raise ValueError('frame limits')
    return HEADER.pack(channel,len(data))+data

class Receiver:
    def __init__(self):
        self.pending=bytearray()
        self.outputs=[[] for i in range(4)]

    def feed(self,data):
        self.pending.extend(data)
        while len(self.pending)>=HEADER.size:
            channel,size=HEADER.unpack_from(self.pending)
            if channel>=4 or not 1<=size<=256:
                raise ValueError('bad header; reset required')
            end=HEADER.size+size
            if len(self.pending)<end: break
            self.outputs[channel].append(bytes(self.pending[HEADER.size:end]))
            del self.pending[:end]
