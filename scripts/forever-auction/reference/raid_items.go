// Compiled in the pinned WoWSims assets/database package by build.sh.
package database

import (
	_ "embed"
	"fmt"

	"github.com/wowsims/forever/sim/core/proto"
	"google.golang.org/protobuf/encoding/protojson"
)

//go:embed raid-items.json
var raidItems []byte

func appendRaidItems(db *proto.UIDatabase) {
	extra := new(proto.UIDatabase)
	if err := protojson.Unmarshal(raidItems, extra); err != nil {
		panic(err)
	}
	seen := map[int32]bool{}
	for _, item := range db.Items {
		seen[item.Id] = true
	}
	for _, item := range extra.Items {
		if seen[item.Id] {
			panic(fmt.Sprintf("duplicate raid item %d", item.Id))
		}
		seen[item.Id] = true
		db.Items = append(db.Items, item)
	}
}
