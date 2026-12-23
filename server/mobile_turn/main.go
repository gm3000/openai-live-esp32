// StackChan mobile. Only paired browser sessions can acquire allocations;
// only UDP endpoints from the corresponding Live answer can receive packets.
package main

import (
	"encoding/json"
	"errors"
	"io"
	"log"
	"net"
	"net/netip"
	"os"
	"sync"
	"sync/atomic"
	"time"

	"github.com/pion/logging"
	"github.com/pion/turn/v5"
)

const address = "192.168.0.120"
const realm = "stackchan.home"

var home = netip.MustParsePrefix("192.168.0.0/24")
var denied = errors.New("not allowed")

// Counters are accessible only through the user-private local control socket.
var rx, tx, failed, authOK, authDenied, allocated, peerRx, peerTx, rejected, sendFailed atomic.Uint64

type request struct {
	Op, User, Password, Source string
	Peers                      []string
}
type grant struct {
	source  netip.Addr
	key     []byte
	expires time.Time
	peers   map[netip.AddrPort]bool
}
type registry struct {
	sync.RWMutex
	grants map[string]*grant
}

func (r *registry) apply(q request) bool {
	r.Lock()
	defer r.Unlock()
	now := time.Now()
	for id, g := range r.grants {
		if !now.Before(g.expires) {
			delete(r.grants, id)
		}
	}
	if q.Op == "health" {
		return true
	}
	if len(q.User) != 32 {
		return false
	}
	g := r.grants[q.User]
	switch q.Op {
	case "issue":
		ip, err := netip.ParseAddr(q.Source)
		if err != nil || !home.Contains(ip) || len(q.Password) < 32 || g != nil || len(r.grants) >= 128 {
			return false
		}
		r.grants[q.User] = &grant{ip, turn.GenerateAuthKey(q.User, realm, q.Password), now.Add(90 * time.Second), nil}
	case "bind":
		if g == nil || g.peers != nil || len(q.Peers) == 0 || len(q.Peers) > 32 {
			return false
		}
		peers := map[netip.AddrPort]bool{}
		for _, s := range q.Peers {
			a, err := netip.ParseAddrPort(s)
			if err != nil || !a.Addr().Is4() || !a.Addr().IsGlobalUnicast() || a.Addr().IsPrivate() || a.Port() == 0 {
				return false
			}
			peers[a] = true
		}
		g.peers = peers
		g.expires = now.Add(time.Hour)
	case "drop":
		delete(r.grants, q.User)
	default:
		return false
	}
	return true
}
func (r *registry) allocating(id, _ string, _ net.Addr) bool {
	r.RLock()
	defer r.RUnlock()
	g := r.grants[id]
	return g != nil && g.peers == nil && time.Now().Before(g.expires)
}

func (r *registry) auth(a *turn.RequestAttributes) (string, []byte, bool) {
	r.RLock()
	defer r.RUnlock()
	g := r.grants[a.Username]
	udp, ok := a.SrcAddr.(*net.UDPAddr)
	if !ok || g == nil || a.Realm != realm || !time.Now().Before(g.expires) || udp.AddrPort().Addr().Unmap() != g.source {
		authDenied.Add(1)
		return "", nil, false
	}
	authOK.Add(1)
	return a.Username, g.key, true
}
func (r *registry) allows(id string, addr net.Addr) bool {
	a, ok := addr.(*net.UDPAddr)
	if !ok {
		return false
	}
	r.RLock()
	defer r.RUnlock()
	g := r.grants[id]
	return g != nil && g.peers[netip.AddrPortFrom(a.AddrPort().Addr().Unmap(), uint16(a.Port))] && time.Now().Before(g.expires)
}

type filtered struct {
	net.PacketConn
	allowed func(net.Addr) bool
}

func (f filtered) ReadFrom(b []byte) (int, net.Addr, error) {
	for {
		n, a, e := f.PacketConn.ReadFrom(b)
		if e != nil || f.allowed(a) {
			if e == nil {
				if f.LocalAddr().(*net.UDPAddr).Port == 3478 {
					rx.Add(1)
				} else {
					peerRx.Add(1)
				}
			}
			return n, a, e
		}
	}
}
func (f filtered) WriteTo(b []byte, a net.Addr) (int, error) {
	if !f.allowed(a) {
		rejected.Add(1)
		return 0, denied
	}
	n, err := f.PacketConn.WriteTo(b, a)
	if f.LocalAddr().(*net.UDPAddr).Port == 3478 {
		if err == nil {
			tx.Add(1)
		} else {
			failed.Add(1)
		}
	} else if err == nil {
		peerTx.Add(1)
	} else {
		sendFailed.Add(1)
	}
	return n, err
}

type generator struct {
	*turn.RelayAddressGeneratorPortRange
	r *registry
}

func (g generator) AllocatePacketConn(c turn.AllocateListenerConfig) (net.PacketConn, net.Addr, error) {
	if c.Network != "udp4" || c.UserID == "" || c.RequestedPort != 0 {
		return nil, nil, denied
	}
	conn, relay, e := g.RelayAddressGeneratorPortRange.AllocatePacketConn(c)
	if e != nil {
		return nil, nil, e
	}
	allocated.Add(1)
	return filtered{conn, func(a net.Addr) bool { return g.r.allows(c.UserID, a) }}, relay, nil
}
func (generator) AllocateListener(turn.AllocateListenerConfig) (net.Listener, net.Addr, error) {
	return nil, nil, denied
}
func (generator) AllocateConn(turn.AllocateConnConfig) (net.Conn, error) { return nil, denied }
func main() {
	r := &registry{grants: make(map[string]*grant)}
	udp, err := net.ListenPacket("udp4", address+":3478")
	if err != nil {
		log.Fatal(err)
	}
	defer udp.Close()
	lan := filtered{udp, func(a net.Addr) bool {
		u, ok := a.(*net.UDPAddr)
		return ok && home.Contains(u.AddrPort().Addr().Unmap())
	}}
	gen := generator{&turn.RelayAddressGeneratorPortRange{RelayAddress: net.ParseIP(address), Address: address, MinPort: 49160, MaxPort: 49179, MaxRetries: 40}, r}
	logger := logging.NewDefaultLoggerFactory()
	logger.Writer = io.Discard
	srv, err := turn.NewServer(turn.ServerConfig{Realm: realm, AuthHandler: r.auth, QuotaHandler: r.allocating, LoggerFactory: logger,
		PacketConnConfigs: []turn.PacketConnConfig{{PacketConn: lan, RelayAddressGenerator: gen,
			PermissionHandler: func(_ net.Addr, ip net.IP) bool { return ip.To4() != nil && ip.IsGlobalUnicast() && !ip.IsPrivate() },
		}}})
	if err != nil {
		log.Fatal(err)
	}
	defer srv.Close()
	const path = "turn.sock"
	if file, e := os.Lstat(path); e == nil && file.Mode()&os.ModeSocket != 0 {
		if e = os.Remove(path); e != nil {
			log.Fatal(e)
		}
	}
	ctl, err := net.Listen("unix", path)
	if err != nil {
		log.Fatal(err)
	}
	defer ctl.Close()
	if err = os.Chmod(path, 0600); err != nil {
		log.Fatal(err)
	}
	for {
		conn, e := ctl.Accept()
		if e != nil {
			log.Fatal(e)
		}
		conn.SetDeadline(time.Now().Add(time.Second))
		var q request
		ok := json.NewDecoder(io.LimitReader(conn, 4096)).Decode(&q) == nil && r.apply(q)
		if q.Op == "stats" {
			_ = json.NewEncoder(conn).Encode(map[string]uint64{"rx": rx.Load(), "tx": tx.Load(), "failed": failed.Load(), "auth": authOK.Load(), "denied": authDenied.Load(), "allocated": allocated.Load(), "peer_rx": peerRx.Load(), "peer_tx": peerTx.Load(), "blocked": rejected.Load(), "peer_error": sendFailed.Load()})
		} else {
			_ = json.NewEncoder(conn).Encode(ok)
		}
		conn.Close()
	}
}
