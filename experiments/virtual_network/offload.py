import socket,ctypes,sys,fcntl,struct
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
for name in sys.argv[1:]:
 for code in [0x1f,0x24,0x2c]:
  val=ctypes.create_string_buffer(struct.pack('II',code,0)); req=struct.pack('16sP',name.encode(),ctypes.addressof(val)).ljust(40,b'\x00')
  try:fcntl.ioctl(s,0x8946,req);print(name,hex(code),'disabled')
  except OSError as e:raise RuntimeError((name,hex(code),e))
