namespace eval ::jetvideo {
    variable canvas .root.canvas
    variable cell 104
    variable lastFrame -1
}

proc ::jetvideo::tilt {angle} {
    variable cell
    variable lastFrame
    set frame [expr {min(14, max(0, 7 + round($angle / 3.0)))}]
    if {$frame == $lastFrame} { return }
    set x [expr {$frame * $cell}]
    badge copy badgeStrip -from $x 0 [expr {$x + $cell}] $cell -to 0 0 -compositingrule set
    set lastFrame $frame
}

proc ::jetvideo::fade {tag start duration color elapsed} {
    variable canvas
    if {$elapsed < $start} { return }
    set alpha [expr {min(1.0, ($elapsed - $start) / double($duration))}]
    set rgb {}
    foreach bg {17 16 33} fg $color {
        lappend rgb [expr {round($bg + ($fg - $bg) * $alpha)}]
    }
    $canvas itemconfigure $tag -state normal -fill [format "#%02x%02x%02x" {*}$rgb]
}

proc ::jetvideo::animate {} {
    variable canvas
    variable started
    variable pulsePhase
    set ms [expr {max(0, [clock milliseconds] - $started)}]
    if {$ms < 330} {
        set progress [expr {$ms / 330.0}]
        set y [expr {26 + 122 * $progress * $progress}]
        set angle [expr {-12 + 30 * $progress}]
    } elseif {$ms < 1020} {
        set t [expr {($ms - 330) / 1000.0}]
        set damp [expr {exp(-5.5 * $t)}]
        set y [expr {148 + 18 * $damp * sin(19 * $t)}]
        set angle [expr {18 * $damp * cos(17 * $t)}]
    } else {
        set y 148
        set angle 0
    }
    tilt $angle
    $canvas coords logo 220 $y
    fade title 250 320 {244 243 255} $ms
    fade subtitle 440 370 {207 204 223} $ms
    if {$ms >= 1020} {
        $canvas itemconfigure loading -state normal
        set pulsePhase 0
        after idle ::jetvideo::pulse
    }
    if {$ms < 1020} { after 32 ::jetvideo::animate }
}

proc ::jetvideo::pulse {} {
    variable canvas
    variable pulsePhase
    foreach index {0 1 2} tag {dot1 dot2 dot3} {
        set level [expr {round(86 + 112 * (0.5 + 0.5 * sin(($pulsePhase - $index) * 1.35)))}]
        $canvas itemconfigure $tag -fill [format "#%02x%02x%02x" $level 128 250]
    }
    incr pulsePhase
    after 100 ::jetvideo::pulse
}

namespace eval ::jetvideo {
    variable pulsePhase 0
    wm title . JetVideo
    $canvas create text 220 62 -tags title -state hidden -font {{Segoe UI} -28 bold} -text JetVideo
    $canvas create text 220 224 -tags subtitle -state hidden -font {{Segoe UI} -13} -text {Automatic Video Publisher}
    $canvas create oval 193 251 199 257 -tags dot1 -state hidden -outline {}
    $canvas create oval 217 251 223 257 -tags dot2 -state hidden -outline {}
    $canvas create oval 241 251 247 257 -tags dot3 -state hidden -outline {}
    $canvas addtag loading withtag dot1
    $canvas addtag loading withtag dot2
    $canvas addtag loading withtag dot3
    if {[catch {
        image create photo badgeStrip -format png -data {@LOGO_SPRITES@}
        image create photo badge -width $cell -height $cell
        $canvas create image 220 148 -tags logo -image badge
        set started [clock milliseconds]
        animate
    }]} {
        $canvas itemconfigure title -state normal -fill #f4f3ff
        $canvas itemconfigure subtitle -state normal -fill #cfccdf
    }
}
