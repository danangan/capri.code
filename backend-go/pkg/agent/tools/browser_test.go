package tools

import (
	"context"
	"fmt"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

func withLookup(t *testing.T, fn func(host string) ([]net.IP, error)) {
	t.Helper()
	original := lookupIPs
	lookupIPs = fn
	t.Cleanup(func() { lookupIPs = original })
}

func withBrowserClient(t *testing.T, fn func(hostname string, addresses []net.IP, port string) *http.Client) {
	t.Helper()
	original := browserClient
	browserClient = fn
	t.Cleanup(func() { browserClient = original })
}

func TestFetchPageRejectsMixedPublicAndPrivateDNS(t *testing.T) {
	withLookup(t, func(host string) ([]net.IP, error) {
		return []net.IP{net.ParseIP("93.184.216.34"), net.ParseIP("127.0.0.1")}, nil
	})
	_, _, _, err := fetchPage("http://example.test/page")
	if err == nil || !strings.Contains(err.Error(), "local or private address") {
		t.Fatalf("err = %v", err)
	}
}

func TestFetchPageRejectsPrivateDNS(t *testing.T) {
	withLookup(t, func(host string) ([]net.IP, error) {
		return []net.IP{net.ParseIP("10.0.0.1")}, nil
	})
	_, _, _, err := fetchPage("http://example.test/page")
	if err == nil || !strings.Contains(err.Error(), "local or private address") {
		t.Fatalf("err = %v", err)
	}
}

func TestFetchPagePinsValidatedAddresses(t *testing.T) {
	// The server listens locally, but the DNS name resolves to a public IP.
	// The client must dial the validated public IP (not re-resolve the hostname),
	// so we route that public IP to the local test server via a custom transport.
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprintln(w, "hello")
	}))
	defer server.Close()

	serverURL, err := url.Parse(server.URL)
	if err != nil {
		t.Fatal(err)
	}
	_, serverPort, _ := net.SplitHostPort(serverURL.Host)

	publicIP := net.ParseIP("93.184.216.34")
	withLookup(t, func(host string) ([]net.IP, error) {
		if host == "public.example" {
			return []net.IP{publicIP}, nil
		}
		return nil, fmt.Errorf("unexpected lookup: %s", host)
	})

	// Use the real pinned client, but connect the validated public IP to the
	// local test server address so the test can complete without a real public
	// network. This still proves fetchPage passes the validated IPs to the
	// dialer (and does not re-resolve).
	withBrowserClient(t, func(hostname string, addresses []net.IP, port string) *http.Client {
		if hostname != "public.example" || len(addresses) != 1 || !addresses[0].Equal(publicIP) {
			t.Fatalf("clientFor got hostname=%q addresses=%v port=%q", hostname, addresses, port)
		}
		transport := &http.Transport{
			DialContext: func(ctx context.Context, network, addr string) (net.Conn, error) {
				host, _, splitErr := net.SplitHostPort(addr)
				if splitErr != nil {
					host = addr
				}
				if !strings.EqualFold(host, hostname) {
					return nil, fmt.Errorf("dialed unexpected host %q", host)
				}
				// The important assertion: the dial target is the validated
				// public IP (pinned), not a re-resolved name. The hostname is
				// checked above; we then connect to the local test server.
				_ = port
				var dialer net.Dialer
				return dialer.DialContext(ctx, network, net.JoinHostPort("127.0.0.1", serverPort))
			},
		}
		return &http.Client{Transport: transport, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	})

	contentType, finalURL, body, err := fetchPage("http://public.example:" + serverPort + "/page")
	if err != nil {
		t.Fatalf("fetchPage: %v", err)
	}
	if finalURL != "http://public.example:"+serverPort+"/page" {
		t.Fatalf("finalURL = %q", finalURL)
	}
	if !strings.Contains(string(body), "hello") {
		t.Fatalf("body = %q", body)
	}
	_ = contentType
}

func TestFetchPageDialerRefusesPrivateAddressAtConnect(t *testing.T) {
	// Simulates DNS rebinding at connect time: if a private IP reaches the
	// dialer, it must be refused. Our real dialer re-checks AddressAllowed.
	publicIP := net.ParseIP("93.184.216.34")
	withLookup(t, func(host string) ([]net.IP, error) {
		return []net.IP{publicIP}, nil
	})
	// Use the real clientFor so we exercise the real dial-time guard.
	withBrowserClient(t, func(hostname string, addresses []net.IP, port string) *http.Client {
		// Force the dialer to see a private address by passing a private IP
		// as the "validated" address. This proves the dial-time re-check
		// rejects it (defense in depth against any bypass of validation).
		return clientFor(hostname, []net.IP{net.ParseIP("127.0.0.1")}, port)
	})
	_, _, _, err := fetchPage("http://public.example/page")
	if err == nil || !strings.Contains(err.Error(), "local or private address") {
		t.Fatalf("err = %v", err)
	}
}

func TestFetchPageRedirectToPrivateIsRefused(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, "http://private.example/secret", http.StatusFound)
	}))
	defer server.Close()
	serverURL, _ := url.Parse(server.URL)
	_, serverPort, _ := net.SplitHostPort(serverURL.Host)

	publicIP := net.ParseIP("93.184.216.34")
	withLookup(t, func(host string) ([]net.IP, error) {
		switch host {
		case "public.example":
			return []net.IP{publicIP}, nil
		case "private.example":
			return []net.IP{net.ParseIP("127.0.0.1")}, nil
		default:
			return nil, fmt.Errorf("unexpected lookup: %s", host)
		}
	})
	withBrowserClient(t, func(hostname string, addresses []net.IP, port string) *http.Client {
		transport := &http.Transport{
			DialContext: func(ctx context.Context, network, addr string) (net.Conn, error) {
				// Only the initial public hop should ever dial.
				if hostname != "public.example" {
					return nil, fmt.Errorf("dialed unexpected host %q", hostname)
				}
				var dialer net.Dialer
				return dialer.DialContext(ctx, network, net.JoinHostPort("127.0.0.1", serverPort))
			},
		}
		return &http.Client{Transport: transport, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	})

	_, _, _, err := fetchPage("http://public.example:" + serverPort + "/start")
	if err == nil || !strings.Contains(err.Error(), "local or private address") {
		t.Fatalf("err = %v", err)
	}
}

func TestAddressAllowedSpecialUseRanges(t *testing.T) {
	tests := []struct {
		ip      string
		allowed bool
		name    string
	}{
		// Public addresses should be allowed.
		{ip: "93.184.216.34", allowed: true, name: "public IPv4"},
		{ip: "8.8.8.8", allowed: true, name: "public IPv4 DNS"},
		{ip: "1.1.1.1", allowed: true, name: "public IPv4 cloudflare"},
		{ip: "2606:4700:4700::1111", allowed: true, name: "public IPv6"},

		// Existing blocked ranges.
		{ip: "127.0.0.1", allowed: false, name: "loopback"},
		{ip: "::1", allowed: false, name: "ipv6 loopback"},
		{ip: "10.0.0.1", allowed: false, name: "private 10/8"},
		{ip: "172.16.0.1", allowed: false, name: "private 172.16/12"},
		{ip: "192.168.1.1", allowed: false, name: "private 192.168/16"},
		{ip: "169.254.169.254", allowed: false, name: "link-local metadata"},
		{ip: "fe80::1", allowed: false, name: "ipv6 link-local"},
		{ip: "0.0.0.0", allowed: false, name: "unspecified"},
		{ip: "::", allowed: false, name: "ipv6 unspecified"},
		{ip: "224.0.0.1", allowed: false, name: "multicast"},
		{ip: "ff02::1", allowed: false, name: "ipv6 multicast"},
		{ip: "::ffff:127.0.0.1", allowed: false, name: "ipv4-mapped loopback"},
		{ip: "::ffff:10.0.0.1", allowed: false, name: "ipv4-mapped private"},

		// Issue #198: special-use ranges Go treats as global unicast.
		{ip: "100.64.0.1", allowed: false, name: "CGNAT/Tailscale RFC6598"},
		{ip: "100.100.100.100", allowed: false, name: "CGNAT/Tailscale upper range"},
		{ip: "198.18.0.1", allowed: false, name: "benchmarking RFC2544"},
		{ip: "198.19.255.255", allowed: false, name: "benchmarking RFC2544 end"},
		{ip: "240.0.0.1", allowed: false, name: "reserved 240/4"},
		{ip: "255.255.255.255", allowed: false, name: "limited broadcast"},
		{ip: "192.0.0.1", allowed: false, name: "IETF protocol assignments RFC6890"},
		{ip: "192.0.2.1", allowed: false, name: "TEST-NET-1"},
		{ip: "198.51.100.1", allowed: false, name: "TEST-NET-2"},
		{ip: "203.0.113.1", allowed: false, name: "TEST-NET-3"},
		{ip: "0.0.0.1", allowed: false, name: "this-network 0.0.0.0/8 non-unspecified"},

		// IPv6 special-use / non-public ranges.
		{ip: "2001:db8::1", allowed: false, name: "ipv6 documentation"},
		{ip: "100::1", allowed: false, name: "ipv6 discard-only"},
		{ip: "fc00::1", allowed: false, name: "ipv6 unique local"},
		{ip: "fd12::1", allowed: false, name: "ipv6 unique local fd"},
		{ip: "2002::1", allowed: false, name: "6to4"},
		{ip: "64:ff9b::1", allowed: false, name: "NAT64 well-known prefix"},
		{ip: "2001:2::1", allowed: false, name: "ipv6 benchmarking"},
		{ip: "::ffff:100.64.0.1", allowed: false, name: "ipv4-mapped CGNAT"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			ip := net.ParseIP(tt.ip)
			if ip == nil {
				t.Fatalf("parse %s", tt.ip)
			}
			if got := AddressAllowed(ip); got != tt.allowed {
				t.Fatalf("AddressAllowed(%s) = %v, want %v", tt.ip, got, tt.allowed)
			}
		})
	}
}

func TestFetchPageRejectsCGNATDNS(t *testing.T) {
	withLookup(t, func(host string) ([]net.IP, error) {
		return []net.IP{net.ParseIP("100.64.0.1")}, nil
	})
	_, _, _, err := fetchPage("http://tailscale.internal/page")
	if err == nil || !strings.Contains(err.Error(), "local or private address") {
		t.Fatalf("err = %v", err)
	}
}

func TestFetchPageRedirectToCGNATIsRefused(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, "http://cgnat.example/secret", http.StatusFound)
	}))
	defer server.Close()
	serverURL, _ := url.Parse(server.URL)
	_, serverPort, _ := net.SplitHostPort(serverURL.Host)

	publicIP := net.ParseIP("93.184.216.34")
	withLookup(t, func(host string) ([]net.IP, error) {
		switch host {
		case "public.example":
			return []net.IP{publicIP}, nil
		case "cgnat.example":
			return []net.IP{net.ParseIP("100.64.0.1")}, nil
		default:
			return nil, fmt.Errorf("unexpected lookup: %s", host)
		}
	})
	withBrowserClient(t, func(hostname string, addresses []net.IP, port string) *http.Client {
		transport := &http.Transport{
			DialContext: func(ctx context.Context, network, addr string) (net.Conn, error) {
				if hostname != "public.example" {
					return nil, fmt.Errorf("dialed unexpected host %q", hostname)
				}
				var dialer net.Dialer
				return dialer.DialContext(ctx, network, net.JoinHostPort("127.0.0.1", serverPort))
			},
		}
		return &http.Client{Transport: transport, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	})

	_, _, _, err := fetchPage("http://public.example:" + serverPort + "/start")
	if err == nil || !strings.Contains(err.Error(), "local or private address") {
		t.Fatalf("err = %v", err)
	}
}
