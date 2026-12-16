package database

import (
	"os"
	"testing"

	"github.com/wowsims/forever/sim/core/proto"
	"google.golang.org/protobuf/encoding/protojson"
	pb "google.golang.org/protobuf/proto"
)

// Read through the scorer's loader. Verifying db.json alone misses stale embedded db.bin.
func TestRaidEquipment(t *testing.T) {
	expected := new(proto.UIDatabase)
	data, err := os.ReadFile("expected-raid.json")
	if err != nil {
		t.Fatal(err)
	}
	if err := protojson.Unmarshal(data, expected); err != nil {
		t.Fatal(err)
	}
	actual := make(map[int32]*proto.UIItem)
	for _, item := range Load().Items {
		actual[item.Id] = item
	}
	for _, want := range expected.Items {
		got := actual[want.Id]
		if got == nil || got.WeaponSpeed != want.WeaponSpeed || !pb.Equal(got.ScalingOptions[0], want.ScalingOptions[0]) {
			t.Errorf("embedded raid equipment mismatch for %d (%s)", want.Id, want.Name)
		}
	}
	t.Logf("checked %d raid items", len(expected.Items))
}
