// Temporary LAN-only, bounded datagram receiver for Denali diagnostics.
package main

import (
 "encoding/json"
 "flag"
 "log"
 "net"
 "os"
 "time"
)

func main() {
 listen := flag.String("listen", "192.168.2.1:15514", "IPv4 bind address")
 peer := flag.String("peer", "", "only accept this Surface IPv4 address")
 file := flag.String("file", "kernel.jsonl", "private output path")
 flag.Parse()
 ip := net.ParseIP(*peer)
 if ip == nil || ip.To4() == nil { log.Fatal("explicit IPv4 peer required") }
 addr, err := net.ResolveUDPAddr("udp4", *listen)
 if err != nil || addr.IP == nil || addr.IP.IsUnspecified() { log.Fatal("explicit IPv4 bind address required") }
 c, err := net.ListenUDP("udp4", addr)
 if err != nil { log.Fatal(err) }
 defer c.Close()
 buf := make([]byte, 4097)
 var second int64
 var accepted int
 for {
  n, src, err := c.ReadFromUDP(buf)
  if err != nil { log.Fatal(err) }
  if !src.IP.Equal(ip) || n == 0 || n > 4096 { continue }
  now := time.Now().UTC()
  if now.Unix() != second { second, accepted = now.Unix(), 0 }
  if accepted >= 50 { continue }; accepted++
  // JSON encoding escapes controls and keeps each datagram on one line.
  row, err := json.Marshal(map[string]string{"received":now.Format(time.RFC3339Nano), "source":src.IP.String(), "message":string(buf[:n])})
  if err != nil { log.Fatal(err) }
  st, err := os.Stat(*file)
  if err == nil && st.Size()+int64(len(row)+1) > 4<<20 {
   if err := os.Rename(*file, *file+".1"); err != nil { log.Fatal(err) }
  } else if err != nil && !os.IsNotExist(err) { log.Fatal(err) }
  f, err := os.OpenFile(*file, os.O_WRONLY|os.O_CREATE|os.O_APPEND, 0600)
  if err != nil { log.Fatal(err) }
  if _, err := f.Write(append(row, '\n')); err != nil { log.Fatal(err) }
  if err := f.Close(); err != nil { log.Fatal(err) }
 }
}
