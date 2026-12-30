/* Shadevane landing page — vanilla JS, no dependencies. */
(function () {
  "use strict";

  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!reduceMotion) document.documentElement.classList.add("anim");

  /* ------------------------------------------------------------- mobile nav */
  var toggle = document.getElementById("nav-toggle");
  var links = document.getElementById("nav-links");
  if (toggle && links) {
    toggle.addEventListener("click", function () {
      var open = links.classList.toggle("open");
      toggle.setAttribute("aria-expanded", String(open));
      toggle.textContent = open ? "Close" : "Index";
    });
    links.addEventListener("click", function (event) {
      if (event.target.closest("a")) {
        links.classList.remove("open");
        toggle.setAttribute("aria-expanded", "false");
        toggle.textContent = "Index";
      }
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && links.classList.contains("open")) {
        links.classList.remove("open");
        toggle.setAttribute("aria-expanded", "false");
        toggle.textContent = "Index";
        toggle.focus();
      }
    });
  }

  /* ------------------------------------------------------------------ tabs */
  var tabButtons = Array.prototype.slice.call(document.querySelectorAll('.tab[role="tab"]'));
  function selectTab(button) {
    tabButtons.forEach(function (tab) {
      var selected = tab === button;
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
      var panel = document.getElementById(tab.getAttribute("aria-controls"));
      if (panel) panel.hidden = !selected;
    });
  }
  tabButtons.forEach(function (button, index) {
    button.addEventListener("click", function () { selectTab(button); });
    button.addEventListener("keydown", function (event) {
      var dir = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
      if (!dir) return;
      event.preventDefault();
      var next = tabButtons[(index + dir + tabButtons.length) % tabButtons.length];
      selectTab(next);
      next.focus();
    });
  });

  /* ----------------------------------------------------------- copy buttons */
  function fallbackCopy(text) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    var ok = false;
    try { ok = document.execCommand("copy"); } catch (err) { ok = false; }
    document.body.removeChild(area);
    return ok;
  }

  document.querySelectorAll(".copy-btn").forEach(function (button) {
    var original = button.textContent;
    button.addEventListener("click", function () {
      var target = document.getElementById(button.getAttribute("data-copy"));
      if (!target) return;
      var text = target.textContent.replace(/\u00a0/g, " ");
      function done(ok) {
        button.textContent = ok ? "copied" : "press ctrl+c";
        button.classList.toggle("copied", ok);
        window.setTimeout(function () {
          button.textContent = original;
          button.classList.remove("copied");
        }, 1600);
      }
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(text).then(
          function () { done(true); },
          function () { done(fallbackCopy(text)); }
        );
      } else {
        done(fallbackCopy(text));
      }
    });
  });

  /* --------------------------------------------------------- scroll reveal */
  var revealEls = Array.prototype.slice.call(document.querySelectorAll(".reveal"));
  var animEls = Array.prototype.slice.call(document.querySelectorAll(".anim-in"));
  if (!reduceMotion && "IntersectionObserver" in window) {
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add("in");
          observer.unobserve(entry.target);
        }
      });
    }, { rootMargin: "0px 0px -5% 0px", threshold: 0.05 });
    revealEls.forEach(function (el) { observer.observe(el); });
    animEls.forEach(function (el) { observer.observe(el); });
  } else {
    revealEls.concat(animEls).forEach(function (el) { el.classList.add("in"); });
  }
  // Hero is above the fold: staggered entrance on load.
  window.requestAnimationFrame(function () {
    animEls.forEach(function (el) { el.classList.add("in"); });
  });

  /* --------------------------------------------------------- count-up stats */
  var counters = Array.prototype.slice.call(document.querySelectorAll(".count"));
  if (!reduceMotion && counters.length && "IntersectionObserver" in window) {
    var counterObserver = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        var el = entry.target;
        var to = parseInt(el.getAttribute("data-to"), 10) || 0;
        var start = performance.now();
        var duration = 1100;
        function frame(now) {
          var t = Math.min(1, (now - start) / duration);
          el.textContent = String(Math.round(to * (1 - Math.pow(1 - t, 3))));
          if (t < 1) window.requestAnimationFrame(frame);
        }
        window.requestAnimationFrame(frame);
        counterObserver.unobserve(el);
      });
    }, { threshold: 0.4 });
    counters.forEach(function (el) { counterObserver.observe(el); });
  }

  /* ------------------------------------------- scroll progress & masthead */
  var progress = document.getElementById("progress");
  var masthead = document.getElementById("masthead");
  var ticking = false;
  function onScroll() {
    if (ticking) return;
    ticking = true;
    window.requestAnimationFrame(function () {
      var max = document.documentElement.scrollHeight - window.innerHeight;
      if (progress) progress.style.transform = "scaleX(" + (max > 0 ? window.scrollY / max : 0) + ")";
      if (masthead) masthead.classList.toggle("scrolled", window.scrollY > 40);
      ticking = false;
    });
  }
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  /* ------------------------------------------------------------ filmstrip */
  var strip = document.getElementById("filmstrip");
  var stripFill = document.getElementById("strip-fill");
  var prev = document.getElementById("strip-prev");
  var next = document.getElementById("strip-next");
  if (strip) {
    function stripState() {
      var max = strip.scrollWidth - strip.clientWidth;
      var ratio = max > 0 ? strip.scrollLeft / max : 0;
      if (stripFill) stripFill.style.width = (20 + ratio * 80).toFixed(1) + "%";
    }
    function step(dir) {
      var card = strip.querySelector(".frame-card");
      var delta = card ? card.getBoundingClientRect().width + 24 : strip.clientWidth * 0.8;
      strip.scrollBy({ left: dir * delta, behavior: reduceMotion ? "auto" : "smooth" });
    }
    if (prev) prev.addEventListener("click", function () { step(-1); });
    if (next) next.addEventListener("click", function () { step(1); });
    strip.addEventListener("scroll", stripState, { passive: true });
    stripState();
  }

  /* ---------------------------------------------------------- role pipeline */
  var ROLES = {
    orchestrator: ["Orchestrator", "Locks fidelity, writes the brief, waits for approval.", false],
    researcher: ["Researcher", "Cites at least 3 real references. No Blender writes.", false],
    modeler: ["Modeler", "Geometry, sculpt, Geometry Nodes, UVs. Sole writer, phase 1.", true],
    lookdev: ["Lookdev artist", "PBR materials, shaders, lighting. Sole writer, phase 2.", true],
    delivery: ["Animation & delivery", "Rig, camera, render, MP4, save_blend. Sole writer, phase 3.", true],
    review: ["Review / QA", "Own renders and close-ups. The only agent allowed to say done.", false]
  };
  var roleButtons = Array.prototype.slice.call(document.querySelectorAll(".role"));
  var detail = document.getElementById("pipeline-detail");
  roleButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      var data = ROLES[button.getAttribute("data-role")];
      if (!data || !detail) return;
      roleButtons.forEach(function (b) {
        var active = b === button;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", String(active));
      });
      document.getElementById("role-title").textContent = data[0];
      document.getElementById("role-desc").textContent = data[1];
      var badge = document.getElementById("role-write");
      badge.textContent = data[2] ? "SOLE WRITER" : "READ ONLY";
      badge.classList.toggle("write", data[2]);
      detail.classList.remove("swap");
      void detail.offsetWidth;
      detail.classList.add("swap");
    });
  });

  /* ------------------------------------------------------------- 38 tools */
  var TOOLS = [
    ["get_scene_info", "Inspect scene", "inspect"],
    ["ping", "Bridge check", "inspect"],
    ["get_blender_capabilities", "Engines, devices, add-ons", "inspect"],
    ["validate_scene", "Audit geometry", "inspect"],
    ["get_request_history", "Audit recent calls", "inspect"],
    ["get_request_status", "Check long request", "inspect"],
    ["create_primitive", "Add mesh primitive", "model"],
    ["modify_object", "Transform or rename", "model"],
    ["delete_objects", "Delete by name", "model"],
    ["select_objects", "Set selection", "model"],
    ["add_modifier", "Subsurf, bevel, array…", "model"],
    ["add_geo_nodes", "Geometry Nodes preset", "model"],
    ["optimize_mesh", "Decimate & LODs", "model"],
    ["create_collision_mesh", "Collision proxy", "model"],
    ["pack_uvs", "UV atlas", "model"],
    ["scatter_objects", "Seeded placement", "model"],
    ["import_scene", "glb, fbx, obj, stl", "model"],
    ["export_scene", "glb, fbx, obj, stl", "model"],
    ["run_python", "Full bpy / bmesh studio", "model"],
    ["create_material", "Principled BSDF", "shade"],
    ["build_material", "11 procedural presets", "shade"],
    ["assign_material", "Assign material", "shade"],
    ["edit_material_nodes", "Shader graph recipes", "shade"],
    ["apply_pbr_material", "Local PBR texture set", "shade"],
    ["add_light", "Point, sun, spot, area", "shade"],
    ["set_atmosphere", "Six mood presets", "shade"],
    ["create_camera", "Camera with look_at", "render"],
    ["set_render_settings", "Engine, samples, size", "render"],
    ["render_image", "Still render", "render"],
    ["render_multiview", "Multi-angle contact sheet", "render"],
    ["render_turntable", "Orbit MP4", "render"],
    ["compare_renders", "Before / after PNG", "render"],
    ["keyframe_object", "Key transforms", "render"],
    ["get_viewport_screenshot", "GUI viewport capture", "render"],
    ["create_checkpoint", "Snapshot .blend", "safety"],
    ["list_checkpoints", "List snapshots", "safety"],
    ["restore_checkpoint", "In-session rollback", "safety"],
    ["save_blend", "Save scene", "safety"]
  ];

  var grid = document.getElementById("tool-grid");
  var search = document.getElementById("tool-search");
  var count = document.getElementById("tool-count");
  var pills = Array.prototype.slice.call(document.querySelectorAll(".pill"));
  var activeCat = "all";

  function renderTools() {
    if (!grid) return;
    var q = search ? search.value.trim().toLowerCase() : "";
    var shown = TOOLS.filter(function (t) {
      return (activeCat === "all" || t[2] === activeCat) &&
        (!q || t[0].toLowerCase().indexOf(q) !== -1 || t[1].toLowerCase().indexOf(q) !== -1);
    });
    if (count) count.textContent = String(shown.length) + " / " + TOOLS.length;
    grid.innerHTML = shown.length
      ? shown.map(function (t, i) {
          return '<div class="tool-item" style="--i:' + i + '"><code>' + t[0] + '</code><p>' + t[1] + '</p></div>';
        }).join("")
      : '<div class="tool-empty">No matching tools</div>';
  }

  pills.forEach(function (pill) {
    pill.addEventListener("click", function () {
      activeCat = pill.getAttribute("data-cat");
      pills.forEach(function (p) { p.classList.toggle("active", p === pill); });
      renderTools();
    });
  });
  if (search) search.addEventListener("input", renderTools);
  renderTools();

  /* ------------------------------------------------------------------ year */
  var year = document.getElementById("year");
  if (year) year.textContent = String(new Date().getFullYear());
})();
