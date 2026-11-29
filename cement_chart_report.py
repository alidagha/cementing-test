"""In-memory diagnostic presentation of the prepared Round 8A model."""
from io import BytesIO

import numpy as np
from cement_chart_model import chart_job_kind, _linear_pressure

CHART_ANCHOR = "Pressure and fluid sequence charts: Not provided."
NOT_APPLICABLE = "Pressure and fluid sequence charts: Not applicable for this job type."
COLORS = {"Mud": "#8B1010", "Diesel": "#C19552", "Pre Flush": "#0066E0", "Spacer": "#00C000",
          "Spacer Ahead": "#00C000", "Scavenger": "#C6D2BD", "Main": "#6E6E6E",
          "Lead": "#ABABAB", "Lead #1": "#B8B8B8", "Lead #2": "#A2A2A2", "Tail": "#6E6E6E"}


def prepared_cement_report(state):
    """No UI-dependent engineering: preparation owns validation and rebuilding."""
    return {"kind": chart_job_kind(state.get("job_type")), "model": state.get("_cement_chart_model")}


def _draw_static_security(axis, security):
    """Draw only prepared cells/contacts and aggregate prepared maximum records."""
    from matplotlib.patches import Polygon
    for boundary, color, label, hatch in (("frac", "#FF0000", "Over Frac", "////"),
                                          ("pore", "#FFA500", "Underbalance", "\\\\\\\\")):
        for index, region in enumerate(security["plot_regions"][boundary]):
            pressure = region["hydro_psi"]+region["limit_psi"][::-1]
            depths = region["tvd_m"]+region["tvd_m"][::-1]
            polygon = Polygon(np.column_stack((np.asarray(pressure)/1000., depths)),
                              facecolor=color, edgecolor=color, alpha=.2, hatch=hatch,
                              linewidth=.8, zorder=1.5, label=label if index == 0 else "_nolegend_")
            polygon.set_gid(f"security:region:{boundary}:{index}")
            axis.add_patch(polygon)
    seen = set()
    for index, contact in enumerate(security["crossings"]):
        boundary = contact["boundary"]
        marker, = axis.plot([contact["pressure_psi"]/1000.], [contact["tvd_m"]], linestyle="None",
                            marker="X" if boundary == "frac" else "o", markersize=7,
                            color="#0000FF" if boundary == "frac" else "#00B040",
                            markeredgecolor="black", markeredgewidth=.7, zorder=4,
                            label=f"{boundary.title()} crossing/contact" if boundary not in seen else "_nolegend_")
        marker.set_gid(f"security:contact:{boundary}:{index}")
        seen.add(boundary)
    if security["status"] == "warning":
        lines = [f"Frac violation intervals: {len(security['frac_violations'])}",
                 f"Underbalance intervals: {len(security['pore_violations'])}"]
        for boundary, label in (("frac", "Worst Frac exceedance"), ("pore", "Worst Underbalance")):
            rows = security[boundary+"_violations"]
            if rows:
                worst = max(rows, key=lambda row: row["max_delta_psi"])
                lines.append(f"{label}: {worst['max_delta_psi']:.0f} psi")
                lines.append(f"@ MD {worst['max_at_md_m']:.1f} m / TVD {worst['max_at_tvd_m']:.1f} m")
        text = axis.text(.98, .98, "\n".join(lines), transform=axis.transAxes,
                         ha="right", va="top", fontsize=8, zorder=5,
                         bbox={"facecolor": "white", "edgecolor": "darkorange", "alpha": .9, "pad": 4})
        text.set_gid("security:summary")


def _formation_plot_segments(pressure, domain):
    """Project exposed curves only; canonical formation and analysis stay untouched."""
    if pressure["kind"] == "markers":
        return [pressure]  # Tieback's established shoe-only pressure markers.
    if domain is None:
        return []
    segments = []
    for part in domain["segments"]:
        depths = [part["top_tvd"]] + [tvd for md, tvd in zip(pressure["md_m"], pressure["tvd_m"], strict=True)
                   if part["top_md"] < md < part["bottom_md"]] + [part["bottom_tvd"]]
        segments.append({"tvd_m": depths, **{
            key: [_linear_pressure(pressure["tvd_m"], pressure[key], tvd) for tvd in depths]
            for key in ("pore_psi", "frac_psi")}})
    return segments


def build_chart_figure(model):
    """Draw resolved psi/TVD and Hardware MD/diameters; never synthesize values."""
    if model is None:
        raise ValueError("A prepared Round 8A chart model is required.")
    if not model["static_security_ready"]:
        raise ValueError("Static Well Security is unsupported: TVD decreases along the continuous trajectory.")
    try:
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.patches import Rectangle
        from matplotlib.ticker import MaxNLocator
    except ImportError as exc:
        raise ValueError("Word chart rendering requires matplotlib==3.10.8.") from exc
    figure = Figure(figsize=(11.5, 8.4))
    FigureCanvasAgg(figure)
    try:
        left, right = figure.subplots(1, 2, gridspec_kw={"width_ratios": [1.12, 1]})
        figure.subplots_adjust(top=.91, bottom=.13, left=.09, right=.96, wspace=.28)
        left.set_facecolor("#EFEFEF")
        left.grid(color="white", linewidth=1.1)
        left.set_axisbelow(True)
        hydro, pressure = model["hydrostatic"], model["pore_frac"]
        formation = _formation_plot_segments(pressure, model["static_security"]["domain"])
        for name, values, depths, color in (
                ("Hydrostatic", hydro["pressure_psi"], hydro["tvd_m"], "#FF0000"),
                ("Frac", pressure["frac_psi"], pressure["tvd_m"], "#0000FF"),
                ("Pore", pressure["pore_psi"], pressure["tvd_m"], "#00B040")):
            if not values or len(values) != len(depths) or not np.isfinite([*values, *depths]).all():
                raise ValueError("Prepared Round 8A pressure arrays must be finite and aligned.")
            key = "frac_psi" if name == "Frac" else "pore_psi"
            parts = [(values, depths)] if name == "Hydrostatic" else [(part[key], part["tvd_m"]) for part in formation]
            for index, (part_values, part_depths) in enumerate(parts):
                line, = left.plot(np.asarray(part_values)/1000., part_depths, color=color, linewidth=3.8,
                                 solid_capstyle="round", label=name if index == 0 else "_nolegend_")
                if name != "Hydrostatic" and pressure["kind"] == "markers":
                    line.set_marker("o"); line.set_markersize(8)
                    line.set_markeredgecolor("white"); line.set_markeredgewidth(1.2)
        _draw_static_security(left, model["static_security"])
        left.set_ylim(max(hydro["tvd_m"])*1.04, 0)
        left.set_xlim(left=0)
        left.xaxis.set_major_locator(MaxNLocator(4))
        left.tick_params(axis="x", top=True, labeltop=True, bottom=False, labelbottom=False)
        left.xaxis.set_label_position("top")
        left.set_xlabel("(x 1000) psi")
        left.set_ylabel("TVD (m)")
        left.legend(loc="upper left", fontsize=9, framealpha=1, edgecolor="black", fancybox=False)
        left.set_title("Static Well Security", y=-.10)

        active, outer = model["active_string"], model["enclosing_string"]
        shoe = model["shoe_md"]
        scale = 2./max(s["od_in"] for s in outer)
        def half(segment, field):
            return segment[field]*scale/2.
        def rectangle(x, width, top, bottom, color, gid, hatch=None, edge="none", z=2):
            patch = Rectangle((x,top),width,bottom-top,facecolor=color,edgecolor=edge,
                              hatch=hatch,linewidth=.8,zorder=z)
            patch.set_gid(gid)
            right.add_patch(patch)
        # Split only drawing rectangles at the already-resolved geometry edges.
        # This is not another interval/capacity/placement resolver.
        for fluid in model["annular_intervals"]:
            color = COLORS[fluid["fluid"]]
            for inner in active:
                for enclosing in outer:
                    top = max(fluid["top_md"],inner["top_md"],enclosing["top_md"])
                    bottom = min(fluid["bottom_md"],inner["bottom_md"],enclosing["bottom_md"])
                    if bottom <= top:
                        continue
                    outer_field = "od_in" if enclosing["description"] == "Open Hole Size" else "id_in"
                    a, b = half(inner,"od_in"), half(enclosing,outer_field)
                    for side in (-1,1):
                        rectangle(-b if side<0 else a,b-a,top,bottom,color,"annulus:"+fluid["fluid"])
        for segment in active:
            top, bottom = segment["top_md"],min(segment["bottom_md"],model["float_collar_md"])
            if bottom>top:
                radius=half(segment,"id_in")
                rectangle(-radius,2*radius,top,bottom,COLORS["Mud"],"inside:Mud")
            top, bottom = max(segment["top_md"],model["float_collar_md"]),segment["bottom_md"]
            if bottom>top:
                radius=half(segment,"id_in")
                rectangle(-radius,2*radius,top,bottom,COLORS[model["shoe_track_fluid"]],"shoe-track")
            od, inner = half(segment,"od_in"), half(segment,"id_in")
            for side in (-1,1):
                rectangle(-od if side<0 else inner,od-inner,segment["top_md"],segment["bottom_md"],
                          "white","active-wall",hatch="////",edge="black",z=3)
        for side in (-1,1):
            xs, ys = [], []
            for segment in outer:
                field="od_in" if segment["description"]=="Open Hole Size" else "id_in"
                radius=half(segment,field)
                xs.extend([side*radius,side*radius]);ys.extend([segment["top_md"],segment["bottom_md"]])
            right.plot(xs,ys,color="black",linewidth=1.2)
        deepest=outer[-1]
        radius=half(deepest,"od_in" if deepest["description"]=="Open Hole Size" else "id_in")
        right.plot([-radius,radius],[shoe,shoe],color="black",linewidth=1.6)
        right.plot([-1.1,1.1],[0,0],color="black",linewidth=1.2)
        right.axvline(0,color="gray",ls="--",lw=1,alpha=.55,zorder=1)
        # A compact key keeps very thin valid bands readable without overlapping
        # depth labels or inventing a minimum fluid interval for presentation.
        names=list(dict.fromkeys(row["fluid"] for row in model["annular_intervals"]))
        for index,name in enumerate(names):
            y=.97-index*.047
            right.text(1.03,y,name,transform=right.transAxes,fontsize=8,va="top",color="black")
            right.plot([.99,1.02],[y-.009,y-.009],transform=right.transAxes,color=COLORS[name],lw=5,clip_on=False)
        right.set_ylim(shoe*1.04,-shoe*.025)
        right.set_xlim(-1.12,1.12)
        right.set_ylabel("MD (m)")
        right.set_xticks([])
        right.spines[["top","right","bottom"]].set_visible(False)
        right.set_title("Fluid Sequence",y=-.10)
        # Reserve room for the fluid key within the canvas.
        figure.subplots_adjust(right=.83)
        from chart_fonts import apply_arial
        return apply_arial(figure, dpi=200)
    except Exception:
        figure.clear()
        raise


def render_chart_png(model):
    figure=build_chart_figure(model)
    try:
        output=BytesIO()
        figure.savefig(output,format="png",dpi=200,facecolor="white")
        return output.getvalue()
    finally:
        figure.clear()
