# Reserve site rows in the peripheral ring and land the tile's TopMetal2 supplies.
set cells [file join $::env(PDK_ROOT) $::env(PDK) libs.ref sg13g2_stdcell]
read_liberty [file join $cells lib sg13g2_stdcell_typ_1p20V_25C.lib]
read_lef [file join $cells lef sg13g2_tech.lef]
read_lef [file join $cells lef sg13g2_stdcell.lef]
read_lef $::env(TILE_LEF)
read_verilog $::env(MESH_NETLIST)
link_design noc_mesh
initialize_floorplan -die_area {0 0 1747.2 1747.2} -core_area {4 4 1743.2 1743.2} -site CoreSite
foreach {inst x y orientation} $::env(MESH_PLACEMENTS) {
    place_macro -macro_name $inst -location [list $x $y] -orientation $orientation -exact
}
cut_rows -halo_width_x 0 -halo_width_y 0
make_tracks
add_global_connection -net VDD -pin_pattern {^VDD$} -power
add_global_connection -net VSS -pin_pattern {^VSS$} -ground
global_connect
set_voltage_domain -name CORE -power VDD -ground VSS

# Use the same SG13G2 strap dimensions as the tile. Each macro grid needs
# a connection *down* from its TopMetal2 PG pins to the core TopMetal1 straps.
# klt 0.10.9's macros[].halo requires a strap above the macro PG pin layer.
define_pdn_grid -name grid -voltage_domains CORE -pins TopMetal2
add_pdn_stripe -grid grid -layer Metal1 -width 0.44 -pitch 7.56 -followpins
foreach layer {TopMetal1 TopMetal2} {
    add_pdn_stripe -grid grid -layer $layer -width 2.2 -spacing 4.0 -pitch 75.6 -offset 13.6
}
add_pdn_connect -grid grid -layers {Metal1 TopMetal1}
add_pdn_connect -grid grid -layers {TopMetal1 TopMetal2}
foreach {inst x y orientation} $::env(MESH_PLACEMENTS) {
    define_pdn_grid -macro -name macro_$inst -voltage_domains CORE -instances $inst \
        -halo {0 0 0 0} -grid_over_boundary
    add_pdn_connect -grid macro_$inst -layers {TopMetal1 TopMetal2}
}
pdngen
check_power_grid -net VDD -floorplanning
check_power_grid -net VSS -floorplanning
write_def floorplan.def
