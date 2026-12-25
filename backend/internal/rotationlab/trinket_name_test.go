package rotationlab

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
	"time"
)

func TestTrinketUsesNativeName(t *testing.T) {
	for i := 1; i <= 2; i++ {
		slot := fmt.Sprintf("trinket%d", i)
		change := GearChange{Slot: slot, ItemID: 221023}
		line := serializeGearChange(change)
		if line != slot+"=,id=221023,source=local" {
			t.Fatal(line)
		}
		binary := os.Getenv("GILDRA_ROTATION_SIMC")
		if binary == "" {
			continue
		}
		// The only damaging action is gated on the native name. A placeholder
		// suppresses it even when the item ID and its properties are correct.
		report := filepath.Join(t.TempDir(), "probe.json")
		ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
		cmd := exec.CommandContext(ctx, binary, "warrior=Trinket", "spec=fury", "level=90", "race=dwarf",
			"main_hand=,id=268213,source=local", "off_hand=,id=268213,source=local", line,
			fmt.Sprintf("actions=auto_attack,if=trinket.%d.is.treacherous_transmitter", i),
			"actions+=/wait,sec=1", "max_time=8", "fixed_time=1", "iterations=3", "threads=1", "json2="+report)
		out, err := cmd.CombinedOutput()
		cancel()
		if err != nil {
			t.Fatalf("%v: %s", err, out)
		}
		raw, err := os.ReadFile(report)
		if err != nil {
			t.Fatal(err)
		}
		var result struct {
			Sim struct {
				Players []struct {
					Gear map[string]struct{ Name string }
					Data struct{ DPS struct{ Mean float64 } } `json:"collected_data"`
				}
			}
		}
		if err = json.Unmarshal(raw, &result); err != nil {
			t.Fatal(err)
		}
		actors := result.Sim.Players
		if len(actors) != 1 || actors[0].Gear[slot].Name != "treacherous_transmitter" || actors[0].Data.DPS.Mean <= 0 {
			t.Fatalf("native condition failed for %s", slot)
		}
	}
}
