# Reserve site rows only in the peripheral ring before klt constructs the PDN.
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
write_def floorplan.def
