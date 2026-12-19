package main

import (
	"errors"
	"testing"
	"time"
)

func d(owner string, kind Kind) *Desk {
	return &Desk{ID: owner + string(kind), Owner: owner, Kind: kind, State: StateRunning}
}

func TestPickSlotFree(t *testing.T) {
	slots := []*Desk{d("eleni", KindNormal), nil, nil}
	if s, err := pickSlot(slots, "katerina", 2, 2); err != nil || s != 2 {
		t.Fatalf("wanted free slot 2: got %d %v", s, err)
	}
	if s, err := pickSlot(slots, "katerina", 2, 0); err != nil || s != 1 {
		t.Fatalf("slot 0 is taken, expected first free 1: got %d %v", s, err)
	}
	if s, err := pickSlot(slots, "katerina", 2, -1); err != nil || s != 1 {
		t.Fatalf("no wish: got %d %v", s, err)
	}
}

func TestPickSlotAllInUse(t *testing.T) {
	slots := []*Desk{d("eleni", KindNormal), d("nikos", KindPrivate)}
	if _, err := pickSlot(slots, "katerina", 2, 0); !errors.Is(err, ErrAllInUse) {
		t.Fatalf("expected all in use, got %v", err)
	}
	if ErrAllInUse.Error() != "All desks are in use. You can start one when someone frees a slot." {
		t.Fatal("refusal text differs from the design")
	}
}

func TestPickSlotPerUserAnyKind(t *testing.T) {
	for _, kinds := range [][2]Kind{{KindNormal, KindNormal}, {KindPrivate, KindPrivate}, {KindNormal, KindPrivate}} {
		slots := []*Desk{d("k", kinds[0]), d("k", kinds[1]), nil, nil, nil}
		_, err := pickSlot(slots, "k", 2, 2)
		var le UserLimitError
		if !errors.As(err, &le) {
			t.Fatalf("%v: expected the per-user limit, got %v", kinds, err)
		}
		if err.Error() != "You already have 2 desks. End one to start another." {
			t.Fatalf("refusal text differs from the design: %q", err.Error())
		}
	}
	// a starting desk counts too
	slots := []*Desk{d("k", KindNormal), {Owner: "k", State: StateStarting}, nil}
	if _, err := pickSlot(slots, "k", 2, 2); err == nil {
		t.Fatal("a starting desk must count toward the limit")
	}
	// one desk: a second is fine
	slots = []*Desk{d("k", KindPrivate), nil}
	if s, err := pickSlot(slots, "k", 2, 1); err != nil || s != 1 {
		t.Fatalf("second desk refused: %d %v", s, err)
	}
}

func TestPickSlotLimitBeforeFull(t *testing.T) {
	// a user at the limit in a full room gets the per-user message (the board shows the notice anyway)
	slots := []*Desk{d("k", KindNormal), d("k", KindPrivate)}
	var le UserLimitError
	if _, err := pickSlot(slots, "k", 2, 0); !errors.As(err, &le) {
		t.Fatalf("got %v", err)
	}
}

func TestMemoryFits(t *testing.T) {
	// 14 GiB available, nothing running: fits
	if !memoryFits(14*1024, nil, 2048, 768) {
		t.Fatal("empty node must fit")
	}
	// 4 desks resident at 500 MiB each can still grow by 4*1548 MiB
	res := []int{500, 500, 500, 500}
	if memoryFits(8000, res, 2048, 768) { // 8000-6192=1808 < 2816
		t.Fatal("must count the growth of running desks")
	}
	if !memoryFits(9100, res, 2048, 768) { // 9100-6192=2908 >= 2816
		t.Fatal("should fit")
	}
	// a desk above its cap (page cache, overhead) adds nothing negative
	if !memoryFits(3000, []int{2300}, 2048, 768) {
		t.Fatal("a desk over its cap must not reduce the headroom further")
	}
}

func TestOwnership(t *testing.T) {
	desk := d("nikos", KindPrivate)
	nikos := User{Name: "nikos"}
	maria := User{Name: "maria", Admin: true}
	eleni := User{Name: "eleni"}
	if !canOpen(desk, nikos) || canOpen(desk, maria) || canOpen(desk, eleni) {
		t.Fatal("only the owner opens a desk; admins don't see other screens")
	}
	if !canEnd(desk, nikos) || !canEnd(desk, maria) || canEnd(desk, eleni) {
		t.Fatal("owner and admins end, others don't")
	}
	if canOpen(desk, User{}) || canEnd(desk, User{}) {
		t.Fatal("no user, no access")
	}
	if endReason(desk, nikos) != "self" || endReason(desk, maria) != "admin" {
		t.Fatal("end reasons")
	}
	adminOwn := d("maria", KindNormal)
	if endReason(adminOwn, maria) != "self" {
		t.Fatal("an admin ending their own desk is 'self'")
	}
}

func TestParseUser(t *testing.T) {
	u := parseUser("ioana", "Ioana", "users, tempdesk-admins", "tempdesk-admins")
	if !u.Admin || u.Display != "Ioana" {
		t.Fatalf("%+v", u)
	}
	u = parseUser("tom", "", "tempdesk-admins-not,users", "tempdesk-admins")
	if u.Admin || u.Display != "tom" {
		t.Fatalf("%+v", u)
	}
}

func TestIdle(t *testing.T) {
	t0 := time.Date(2026, 12, 18, 14, 0, 0, 0, time.UTC)
	desk := &Desk{State: StateRunning, IdleSince: t0}
	if idleExpired(desk, t0.Add(14*time.Minute), 15) {
		t.Fatal("14 min < 15")
	}
	if !idleExpired(desk, t0.Add(15*time.Minute), 15) {
		t.Fatal("15 min idle must end")
	}
	// a changed setting applies at once to the same running desk
	if !idleExpired(desk, t0.Add(2*time.Minute), 1) {
		t.Fatal("new idle time 1 min must apply to a running desk")
	}
	if got := endsIn(desk, t0.Add(13*time.Minute), 15); got != 2*time.Minute {
		t.Fatalf("endsIn %v", got)
	}
	// a connected client stops the clock
	clientChange(desk, +1, t0.Add(1*time.Minute))
	if idleExpired(desk, t0.Add(60*time.Minute), 15) || idleFor(desk, t0.Add(60*time.Minute)) != 0 {
		t.Fatal("connected desk is not idle")
	}
	// two tabs: closing one keeps it connected
	clientChange(desk, +1, t0.Add(2*time.Minute))
	clientChange(desk, -1, t0.Add(3*time.Minute))
	if desk.Clients != 1 || idleFor(desk, t0.Add(30*time.Minute)) != 0 {
		t.Fatal("one tab still open")
	}
	// last tab closes: idle restarts from then
	clientChange(desk, -1, t0.Add(40*time.Minute))
	if idleExpired(desk, t0.Add(54*time.Minute), 15) || !idleExpired(desk, t0.Add(55*time.Minute), 15) {
		t.Fatal("idle counts from the last disconnect")
	}
	// starting desks never idle out
	st := &Desk{State: StateStarting, IdleSince: t0}
	if idleExpired(st, t0.Add(time.Hour), 1) {
		t.Fatal("a starting desk is not idle")
	}
	// count never goes negative
	clientChange(desk, -5, t0)
	if desk.Clients != 0 {
		t.Fatal("negative clients")
	}
}

func TestFmtM(t *testing.T) {
	for in, want := range map[float64]string{6.2e6: "6.2 M", 88e6: "88 M", 0.41e6: "0.41 M", 1.08e6: "1.08 M", 540e6: "540 M",
		21.6e6: "21.6 M", 0: "0 M", 5780: "5.8 k", 70: "70", 98.4: "98", 12345: "0.0123 M"} {
		if got := fmtM(in); got != want {
			t.Errorf("fmtM(%v) = %q, want %q", in, got, want)
		}
	}
}

func TestSwapFits(t *testing.T) {
	// 45 GB volume, 8.6 GiB used by PVCs: about 34,700 MiB free; three 8 GiB desks fit with 2 GiB left over.
	if !swapFits(34700, 0, 8192, 2048) || !swapFits(34700-8192, 8192, 8192, 2048) {
		t.Fatal("the first two desks should fit")
	}
	if !swapFits(34700-2*8192, 0, 8192, 2048) {
		t.Fatal("the third desk should fit")
	}
	if swapFits(34700-2*8192, 8192, 8192, 2048) { // a starting desk without its file yet
		t.Fatal("a pending desk's file must count")
	}
	if !swapFits(30875-2*8192, 0, 8192, 2048) { // the second desk's file existed while it started
		t.Fatal("a starting desk whose file is allocated must not count twice")
	}
	if swapFits(9000, 0, 8192, 2048) {
		t.Fatal("8192 + 2048 reserve does not fit in 9000")
	}
}
