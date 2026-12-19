package main

import (
	"errors"
	"fmt"
	"strings"
	"time"
)

// The rules of the slots board: admission, who may open or end a desk, and when a desk is idle.
// Everything here is pure, so desk_test.go covers it without a VM.

type Kind string

const (
	KindNormal  Kind = "normal"
	KindPrivate Kind = "private"
)

func (k Kind) Label() string { // "Normal desk", "Private desk"
	if k == KindPrivate {
		return "Private desk"
	}
	return "Normal desk"
}

func (k Kind) Lower() string { return strings.ToLower(k.Label()) }

type State string

const (
	StateStarting State = "starting"
	StateRunning  State = "running"
	StateEnding   State = "ending"
)

// User comes only from the headers that Envoy sets after the OIDC login (docs/architecture.md).
type User struct {
	Name    string // X-Tempdesk-User (preferred_username)
	Display string // X-Tempdesk-Name, or Name
	Admin   bool   // "tempdesk-admins" in X-Tempdesk-Groups
}

type Desk struct {
	ID        string
	Slot      int // 0-based
	Owner     string
	OwnerName string
	Kind      Kind
	Started   time.Time
	State     State
	Clients   int       // KasmVNC WebSocket connections open through the session proxy
	IdleSince time.Time // when Clients last dropped to 0 (or when the desk became ready)
	vm        *VM
}

// Ended remembers why a desk ended, for its owner's "ended" page.
type Ended struct {
	Owner  string
	Kind   Kind
	Reason string // "self", "admin", "idle", "signout", "failed", "restart"
	By     string // the admin's name for "admin"
	Idle   int    // the idle minutes that applied, for "idle"
	At     time.Time
}

var ErrAllInUse = errors.New("All desks are in use. You can start one when someone frees a slot.")

type UserLimitError struct{ N int }

func (e UserLimitError) Error() string {
	return fmt.Sprintf("You already have %d desks. End one to start another.", e.N)
}

// countOwned is how many slots the user holds, in any state.
func countOwned(slots []*Desk, user string) int {
	n := 0
	for _, d := range slots {
		if d != nil && d.Owner == user && d.State != StateEnding {
			n++
		}
	}
	return n
}

// pickSlot admits a new desk: at most perUser desks per user of any kind, and only into a free slot.
// It takes the wanted slot if it is still free, otherwise the first free one.
func pickSlot(slots []*Desk, user string, perUser, want int) (int, error) {
	if countOwned(slots, user) >= perUser {
		return -1, UserLimitError{perUser}
	}
	free := -1
	for i, d := range slots {
		if d == nil && (free < 0 || i == want) {
			free = i
		}
	}
	if free < 0 {
		return -1, ErrAllInUse
	}
	return free, nil
}

// memoryFits checks the real node memory: every running desk may still grow to its cap, so the part of
// each cap that is not resident yet is counted as taken.
func memoryFits(availMiB int, residentMiB []int, capMiB, reserveMiB int) bool {
	pending := 0
	for _, r := range residentMiB {
		if r < capMiB {
			pending += capMiB - r
		}
	}
	return availMiB-pending >= capMiB+reserveMiB
}

// swapFits checks the swap volume for a new desk's preallocated swap file: the files of running desks
// already take their space; pendingMiB is what desks still starting have yet to allocate.
func swapFits(freeMiB, pendingMiB, swapMiB, reserveMiB int) bool {
	return freeMiB-pendingMiB >= swapMiB+reserveMiB
}

func canOpen(d *Desk, u User) bool { return d != nil && u.Name != "" && d.Owner == u.Name }

func canEnd(d *Desk, u User) bool { return d != nil && u.Name != "" && (d.Owner == u.Name || u.Admin) }

// idleFor is how long a running desk has had no connected client.
func idleFor(d *Desk, now time.Time) time.Duration {
	if d.State != StateRunning || d.Clients > 0 {
		return 0
	}
	return now.Sub(d.IdleSince)
}

// idleExpired applies the current idle setting, so a changed setting applies to running desks too.
func idleExpired(d *Desk, now time.Time, idleMinutes int) bool {
	return d.State == StateRunning && d.Clients == 0 && idleFor(d, now) >= time.Duration(idleMinutes)*time.Minute
}

// endsIn is the time left before an idle desk ends (0 if it is not idle).
func endsIn(d *Desk, now time.Time, idleMinutes int) time.Duration {
	if d.State != StateRunning || d.Clients > 0 {
		return 0
	}
	left := time.Duration(idleMinutes)*time.Minute - idleFor(d, now)
	if left < 0 {
		return 0
	}
	return left
}

// clientChange updates the client count and starts the idle clock when the last client leaves.
func clientChange(d *Desk, delta int, now time.Time) {
	d.Clients += delta
	if d.Clients < 0 {
		d.Clients = 0
	}
	if d.Clients == 0 && delta < 0 {
		d.IdleSince = now
	}
}

func endReason(d *Desk, by User) string {
	if by.Name == d.Owner {
		return "self"
	}
	return "admin"
}

func parseUser(name, display, groups, adminGroup string) User {
	u := User{Name: strings.TrimSpace(name), Display: strings.TrimSpace(display)}
	if u.Display == "" {
		u.Display = u.Name
	}
	for _, g := range strings.Split(groups, ",") {
		if strings.TrimSpace(g) == adminGroup {
			u.Admin = true
		}
	}
	return u
}
