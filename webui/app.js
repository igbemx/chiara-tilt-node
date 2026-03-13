async function refresh() {
  let r = await fetch('/tilt.json');
  let data = await r.json();

  let html = "";
  data.sensors.forEach(s => {
    html += `<div class="sensor-card">
      <h3>${s.id}</h3>
      <p>X: ${s.angle_x_deg.toFixed(3)}°</p>
      <p>Y: ${s.angle_y_deg.toFixed(3)}°</p>
      <p>Z: ${s.angle_z_deg.toFixed(3)}°</p>
    </div>`;
  });

  document.getElementById("sensors").innerHTML = html;
}

setInterval(refresh, 500);
refresh();
