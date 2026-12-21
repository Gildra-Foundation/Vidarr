package rotationlab

import (
	"context"
	"testing"
	"time"
)

func TestJoinCalibration(t *testing.T) {
	key := baselineKey{1}
	for _, success := range []bool{false, true} {
		w := &auctionWarmup{active: key, done: make(chan struct{})}
		other, stop := context.WithTimeout(context.Background(), 100*time.Millisecond)
		defer stop()
		if _, v := w.readOrJoin(other, baselineKey{2}); v != nil || w.joined {
			t.Fatal("different owner or profile")
		}
		ctx, cancel := context.WithTimeout(context.Background(), time.Second)
		result := make(chan *auctionStatWeights, 1)
		go func() { _, v := w.readOrJoin(ctx, key); result <- v }()
		for {
			w.mu.Lock()
			joined := w.joined
			w.mu.Unlock()
			if joined {
				break
			}
			if ctx.Err() != nil {
				cancel()
				t.Fatal("same key failed to join")
			}
			time.Sleep(time.Millisecond)
		}
		if _, v := w.readOrJoin(ctx, key); v != nil {
			t.Fatal("another foreground waiter")
		}
		w.mu.Lock()
		if success {
			w.key = key
			w.weights = &auctionStatWeights{}
			w.expires = time.Now().Add(time.Minute)
		}
		close(w.done)
		w.mu.Unlock()
		if v := <-result; v != w.weights {
			cancel()
			t.Fatal("incorrect hit")
		}
		cancel()
	}
}

func TestJoinCancellation(t *testing.T) {
	key := baselineKey{1}
	w := &auctionWarmup{active: key, done: make(chan struct{})}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, v := w.readOrJoin(ctx, key); v != nil {
		t.Fatal("canceled")
	}
}

func TestJoinDuringCancellation(t *testing.T) {
	key := baselineKey{2}
	w := &auctionWarmup{active: key, done: make(chan struct{})}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	returned := make(chan *auctionStatWeights, 1)
	go func() {
		_, weights := w.readOrJoin(ctx, key)
		returned <- weights
	}()
	deadline := time.After(time.Second)
	for {
		w.mu.Lock()
		started := w.joined
		w.mu.Unlock()
		if started {
			break
		}
		select {
		case <-deadline:
			t.Fatal("join not admitted")
		case <-time.After(time.Millisecond):
		}
	}
	cancel()
	select {
	case value := <-returned:
		if value != nil {
			t.Fatal("unexpected hit")
		}
	case <-deadline:
		t.Fatal("caller stuck on canceled preparation")
	}
}
