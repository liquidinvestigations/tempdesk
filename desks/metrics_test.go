package main

import (
	"fmt"
	"strings"
	"testing"
)

func TestAdmissionCounts(t *testing.T) {
	var s deskStats
	s.admission(KindNormal, nil)
	s.admission(KindPrivate, nil)
	s.admission(KindNormal, ErrAllInUse)
	s.admission(KindNormal, UserLimitError{2})
	s.admission(KindNormal, ErrNoMemory)
	s.admission(KindNormal, fmt.Errorf("unknown kind")) // not counted
	s.ended(KindNormal, "idle")
	if s.started[KindNormal] != 1 || s.started[KindPrivate] != 1 {
		t.Fatalf("started %v", s.started)
	}
	if s.refused["all_in_use"] != 1 || s.refused["user_limit"] != 1 || s.refused["memory"] != 1 || len(s.refused) != 3 {
		t.Fatalf("refused %v", s.refused)
	}
	if s.endedBy[[2]string{"normal", "idle"}] != 1 {
		t.Fatalf("ended %v", s.endedBy)
	}
}

func TestExpo(t *testing.T) {
	e := newExpo()
	e.add("a_total", "counter", "A.", 3, "owner", `x"y\z`)
	e.add("a_total", "counter", "", 1.5, "owner", "b")
	e.add("g", "gauge", "G.", 7)
	var b strings.Builder
	e.write(&b)
	want := "# HELP a_total A.\n# TYPE a_total counter\na_total{owner=\"x\\\"y\\\\z\"} 3\na_total{owner=\"b\"} 1.5\n" +
		"# HELP g G.\n# TYPE g gauge\ng 7\n"
	if b.String() != want {
		t.Fatalf("got\n%s\nwant\n%s", b.String(), want)
	}
}
