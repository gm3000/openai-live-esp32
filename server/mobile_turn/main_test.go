package main

import (
	"github.com/pion/turn/v5"
	"net"
	"net/netip"
	"strings"
	"testing"
	"time"
)

func TestScope(t *testing.T) {
	r := &registry{grants: make(map[string]*grant)}
	name := strings.Repeat("a", 32)
	q := request{Op: "issue", User: name, Source: "192.168.1.2", Password: strings.Repeat("b", 42)}
	if r.apply(q) {
		t.Fatal("outside LAN")
	}
	q.Source = "192.168.0.4"
	if !r.apply(q) || r.apply(q) {
		t.Fatal("issue or replay")
	}
	a := &turn.RequestAttributes{Username: name, Realm: realm, SrcAddr: &net.UDPAddr{IP: net.ParseIP(q.Source)}}
	if _, _, ok := r.auth(a); !ok {
		t.Fatal("auth")
	}
	a.SrcAddr = &net.UDPAddr{IP: net.ParseIP("192.168.0.5")}
	if _, _, ok := r.auth(a); ok {
		t.Fatal("wrong device")
	}
	peer := &net.UDPAddr{IP: net.ParseIP("203.0.113.2"), Port: 4444}
	if r.allows(name, peer) {
		t.Fatal("before answer")
	}
	if r.apply(request{Op: "bind", User: name, Peers: []string{"192.168.0.1:443"}}) {
		t.Fatal("local peer")
	}
	bind := request{Op: "bind", User: name, Peers: []string{peer.String()}}
	if !r.apply(bind) || r.apply(bind) || !r.allows(name, peer) {
		t.Fatal("session binding")
	}
	peer.Port++
	if r.allows(name, peer) {
		t.Fatal("wrong port")
	}
	peer.Port--
	r.grants[name].expires = time.Now().Add(-time.Second)
	if r.allows(name, peer) {
		t.Fatal("expired")
	}
	if !r.apply(q) || !r.apply(bind) || !r.apply(request{Op: "drop", User: name}) || r.allows(name, peer) {
		t.Fatal("close")
	}
}

// Test with real TURN packets and three ephemeral loopback endpoints.
func TestLoopback(t *testing.T) {
	open := func() net.PacketConn {
		c, e := net.ListenPacket("udp4", "127.0.0.1:0")
		if e != nil {
			t.Fatal(e)
		}
		t.Cleanup(func() { c.Close() })
		return c
	}
	listener, client, peer := open(), open(), open()
	user, password := "local-test", strings.Repeat("t", 32)
	g := &grant{source: netip.MustParseAddr("127.0.0.1"), key: turn.GenerateAuthKey(user, realm, password), expires: time.Now().Add(time.Minute)}
	r := &registry{grants: map[string]*grant{user: g}}
	gen := generator{&turn.RelayAddressGeneratorPortRange{RelayAddress: net.ParseIP("127.0.0.1"), Address: "127.0.0.1", MinPort: 49160, MaxPort: 49179}, r}
	server, e := turn.NewServer(turn.ServerConfig{Realm: realm, AuthHandler: r.auth, QuotaHandler: r.allocating, PacketConnConfigs: []turn.PacketConnConfig{{PacketConn: listener, RelayAddressGenerator: gen}}})
	if e != nil {
		t.Fatal(e)
	}
	defer server.Close()
	c, e := turn.NewClient(&turn.ClientConfig{TURNServerAddr: listener.LocalAddr().String(), Username: user, Password: password, Conn: client})
	if e != nil {
		t.Fatal(e)
	}
	defer c.Close()
	if e = c.Listen(); e != nil {
		t.Fatal(e)
	}
	a, e := c.Allocate()
	if e != nil {
		t.Fatal(e)
	}
	defer a.Close()
	r.Lock()
	g.peers = map[netip.AddrPort]bool{netip.MustParseAddrPort(peer.LocalAddr().String()): true}
	r.Unlock()
	until := time.Now().Add(2 * time.Second)
	peer.SetDeadline(until)
	a.SetDeadline(until)
	if _, e = a.WriteTo([]byte("test"), peer.LocalAddr()); e != nil {
		t.Fatal(e)
	}
	b := make([]byte, 32)
	n, src, e := peer.ReadFrom(b)
	if e != nil || string(b[:n]) != "test" {
		t.Fatalf("outbound: %v", e)
	}
	if _, e = peer.WriteTo([]byte("back"), src); e != nil {
		t.Fatal(e)
	}
	n, _, e = a.ReadFrom(b)
	if e != nil || string(b[:n]) != "back" {
		t.Fatalf("inbound: %v", e)
	}
}
