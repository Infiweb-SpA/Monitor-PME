"""Blueprint de ingesta de datos."""
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required
from app.extensions import db
from app.models.pme import AccionPME, DimensionPME, ObjetivoPME, Curso
from app.models.metrics import (RegistroAppPonderado, MetricaSIGE, ParticipacionAccion,
                                 Estudiante, DefinicionIndicador, MedicionIndicador)
from app.services.pme_engine import procesar_indicadores_accion, desglosar_periodo

ingesta_bp = Blueprint("ingesta", __name__, template_folder="../templates/ingesta")

# Año de gestión y rangos fijos de semestre (formato periodo "YYYY-MM")
ANIO_GESTION = 2026
SEMESTRES = {
    "2026-S1": ("2026-03", "2026-06"),
    "2026-S2": ("2026-07", "2026-10"),
}
ETIQUETAS_SEMESTRE = {
    "2026-S1": "Promedio semestre 1 (2026-03 a 2026-06)",
    "2026-S2": "Promedio semestre 2 (2026-07 a 2026-10)",
}


@ingesta_bp.route("/")
@login_required
def index():
    """Panel principal de ingesta de datos."""
    acciones = AccionPME.query.filter(AccionPME.estado.in_(["Planificada", "En Ejecución"])).all()
    dimensiones = DimensionPME.query.all()
    estudiantes = Estudiante.query.filter_by(activo=True).all()
    cursos = Curso.query.order_by(Curso.nombre).all()
    # Asignaturas distintas ya registradas (para asociar competencias)
    asignaturas = [r[0] for r in db.session.query(RegistroAppPonderado.asignatura).distinct().all()]
    # Periodos disponibles en F-4: meses del año de gestión (marzo a diciembre)
    meses_gestion = [f"{ANIO_GESTION}-{m:02d}" for m in range(3, 13)]
    return render_template("ingesta/index.html", acciones=acciones,
                           dimensiones=dimensiones, estudiantes=estudiantes,
                           cursos=cursos, asignaturas=asignaturas,
                           meses_gestion=meses_gestion,
                           semestres=SEMESTRES, etiquetas_semestre=ETIQUETAS_SEMESTRE)


# --- NUEVO: Endpoint AJAX para indicadores de una acción ---
@ingesta_bp.route("/indicadores_de_accion/<int:accion_id>")
@login_required
def indicadores_de_accion(accion_id):
    """Retorna los indicadores activos definidos para una acción (JSON)."""
    defs = DefinicionIndicador.query.filter_by(accion_id=accion_id, activo=True).all()
    resultado = []
    for d in defs:
        resultado.append({
            "id": d.id,
            "nombre": d.nombre,
            "tipo": d.tipo,
            "descripcion": d.descripcion or "",
            "unidad_medida": d.unidad_medida or "",
            "direccion": d.direccion,
            "linea_base": d.linea_base,
            "meta": d.meta,
            "peso": d.peso,
            "asignatura": d.asignatura or "Transversal",
        })
    return jsonify(resultado)


@ingesta_bp.route("/accion_detalle/<int:accion_id>")
@login_required
def accion_detalle(accion_id):
    """Retorna detalles de una acción incluyendo cursos objetivo y control (JSON).

    Si las FK nuevas (curso_objetivo_id / curso_control_id) son NULL, intenta
    resolver el curso por nombre desde los campos legacy de texto para mantener
    compatibilidad con acciones creadas previamente.
    """
    accion = AccionPME.query.get(accion_id)
    if not accion:
        return jsonify({"error": "Acción no encontrada"}), 404

    curso_objetivo_id = accion.curso_objetivo_id
    curso_control_id = accion.curso_control_id
    curso_objetivo_nombre = accion.curso_objetivo_rel.nombre if accion.curso_objetivo_rel else None
    curso_control_nombre = accion.curso_control_rel.nombre if accion.curso_control_rel else None

    # Resolver por nombre desde campos legacy si las FK están vacías
    if not curso_objetivo_id and accion.curso_objetivo:
        curso = Curso.query.filter(
            Curso.nombre.ilike(f"%{accion.curso_objetivo.strip()}%") |
            Curso.nombre.ilike(f"%{accion.curso_objetivo.strip().split('-')[0].strip()}%")
        ).first()
        if curso:
            curso_objetivo_id = curso.id
            curso_objetivo_nombre = curso.nombre

    if not curso_control_id and accion.curso_control:
        curso = Curso.query.filter(
            Curso.nombre.ilike(f"%{accion.curso_control.strip()}%") |
            Curso.nombre.ilike(f"%{accion.curso_control.strip().split('-')[0].strip()}%")
        ).first()
        if curso:
            curso_control_id = curso.id
            curso_control_nombre = curso.nombre

    resultado = {
        "id": accion.id,
        "nombre": accion.nombre,
        "curso_objetivo_id": curso_objetivo_id,
        "curso_control_id": curso_control_id,
        "curso_objetivo_nombre": curso_objetivo_nombre,
        "curso_control_nombre": curso_control_nombre,
    }
    return jsonify(resultado)


# --- NUEVO: Guardar mediciones de indicadores ---
@ingesta_bp.route("/medicion_indicador", methods=["POST"])
@login_required
def cargar_medicion_indicador():
    """Carga mediciones de indicadores para un estudiante en un periodo."""
    estudiante_id = request.form.get("estudiante_id")
    periodo = request.form.get("periodo")
    accion_id = request.form.get("accion_id")

    if not all([estudiante_id, periodo, accion_id]):
        flash("Acción, estudiante y periodo son obligatorios", "error")
        return redirect(url_for("ingesta.index"))

    indicador_ids = request.form.getlist("med_indicador_id[]")
    valores = request.form.getlist("med_valor[]")
    observaciones = request.form.getlist("med_observacion[]")

    if not indicador_ids:
        flash("No se encontraron indicadores. Defina indicadores en F-1 primero.", "warning")
        return redirect(url_for("ingesta.index"))

    guardados = 0
    for i, ind_id in enumerate(indicador_ids):
        valor_str = valores[i].strip() if i < len(valores) else ""
        if not valor_str:
            continue
        try:
            valor = float(valor_str)
        except ValueError:
            continue
        obs = observaciones[i].strip() if i < len(observaciones) else ""
        medicion = MedicionIndicador(
            indicador_def_id=int(ind_id),
            estudiante_id=int(estudiante_id),
            periodo=periodo,
            valor=valor,
            observacion=obs if obs else None,
        )
        db.session.add(medicion)
        guardados += 1

    if guardados > 0:
        db.session.commit()
        flash(f"{guardados} medición(es) registrada(s) para periodo {periodo}. "
              f"Use F-4 para registrar participación y disparar el motor.", "success")
    else:
        flash("No se registraron mediciones (complete al menos un valor).", "warning")

    return redirect(url_for("ingesta.index"))


# --- Rutas existentes (sin cambios) ---

@ingesta_bp.route("/periodos_estudiante")
@login_required
def periodos_estudiante():
    """Devuelve los periodos disponibles para un estudiante en una asignatura (JSON)."""
    estudiante_id = request.args.get("estudiante_id")
    asignatura = request.args.get("asignatura")
    if not all([estudiante_id, asignatura]):
        return jsonify({"periodos": []})
    try:
        eid = int(estudiante_id)
    except (TypeError, ValueError):
        return jsonify({"error": "estudiante_id inválido"}), 400
    regs = RegistroAppPonderado.query.filter_by(
        estudiante_id=eid,
        asignatura=asignatura,
    ).all()
    periodos = sorted({r.periodo for r in regs})
    return jsonify({"periodos": periodos})


@ingesta_bp.route("/notas_estudiante")
@login_required
def notas_estudiante():
    """Devuelve notas/asistencia existentes para un estudiante/periodo/asignatura (JSON)."""
    estudiante_id = request.args.get("estudiante_id")
    periodo = request.args.get("periodo")
    asignatura = request.args.get("asignatura")
    if not all([estudiante_id, periodo, asignatura]):
        return jsonify({"existe": False})
    try:
        eid = int(estudiante_id)
    except (TypeError, ValueError):
        return jsonify({"error": "estudiante_id inválido"}), 400
    reg = RegistroAppPonderado.query.filter_by(
        estudiante_id=eid,
        periodo=periodo,
        asignatura=asignatura,
    ).order_by(
        RegistroAppPonderado.fecha_registro.desc(),
        RegistroAppPonderado.id.desc(),
    ).first()
    if not reg:
        return jsonify({"existe": False})
    return jsonify({
        "existe": True,
        "promedio_notas": reg.promedio_notas,
        "porcentaje_asistencia": reg.porcentaje_asistencia,
    })


def _meses_entre(desde, hasta):
    """Lista los periodos "YYYY-MM" inclusivos entre dos limites."""
    try:
        y1, m1 = int(desde[:4]), int(desde[5:7])
        y2, m2 = int(hasta[:4]), int(hasta[5:7])
    except (ValueError, IndexError, TypeError):
        return []
    meses = []
    y, m = y1, m1
    while (y, m) <= (y2, m2):
        meses.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            m = 1
            y += 1
        if len(meses) > 120:  # corte de seguridad
            break
    return meses


@ingesta_bp.route("/notas_periodos")
@login_required
def notas_periodos():
    """Notas/asistencia de un estudiante en una asignatura, opcionalmente en un rango.

    Sin `desde`/`hasta` devuelve todos los periodos con registro.
    Con rango devuelve el promedio simple de los meses que SÍ tienen datos
    (los meses sin registro se excluyen, no se cuentan como 0), mas el
    desglose minimo/maximo y los meses faltantes del rango.
    """
    estudiante_id = request.args.get("estudiante_id")
    asignatura = request.args.get("asignatura")
    desde = (request.args.get("desde") or "").strip()
    hasta = (request.args.get("hasta") or "").strip()

    if not estudiante_id or not asignatura:
        return jsonify({"existe": False, "periodos": [], "registros": []})
    try:
        eid = int(estudiante_id)
    except (TypeError, ValueError):
        return jsonify({"error": "estudiante_id inválido"}), 400

    query = RegistroAppPonderado.query.filter_by(
        estudiante_id=eid, asignatura=asignatura
    )
    if desde:
        query = query.filter(RegistroAppPonderado.periodo >= desde)
    if hasta:
        query = query.filter(RegistroAppPonderado.periodo <= hasta)

    # Orden por periodo ascendente y, dentro del mismo periodo, el registro
    # mas reciente primero: si hay duplicados se usa la fila mas nueva.
    # El desempate por id garantiza determinismo cuando fecha_registro coincide.
    regs = query.order_by(
        RegistroAppPonderado.periodo.asc(),
        RegistroAppPonderado.fecha_registro.desc(),
        RegistroAppPonderado.id.desc(),
    ).all()

    vistos = set()
    registros = []
    for r in regs:
        if r.periodo in vistos:
            continue
        vistos.add(r.periodo)
        registros.append({
            "periodo": r.periodo,
            "promedio_notas": r.promedio_notas,
            "porcentaje_asistencia": r.porcentaje_asistencia,
        })

    meses_rango = _meses_entre(desde, hasta) if (desde and hasta) else []
    faltantes = [m for m in meses_rango if m not in vistos]

    if not registros:
        return jsonify({
            "existe": False,
            "periodos": [],
            "registros": [],
            "n_periodos": 0,
            "n_periodos_rango": len(meses_rango),
            "periodos_faltantes": faltantes,
            "desde": desde or None,
            "hasta": hasta or None,
        })

    notas = [r["promedio_notas"] for r in registros]
    asist = [r["porcentaje_asistencia"] for r in registros]

    return jsonify({
        "existe": True,
        "periodos": [r["periodo"] for r in registros],
        "registros": registros,
        "promedio_notas": round(sum(notas) / len(notas), 2),
        "porcentaje_asistencia": round(sum(asist) / len(asist), 1),
        "nota_min": round(min(notas), 2),
        "nota_max": round(max(notas), 2),
        "asist_min": round(min(asist), 1),
        "asist_max": round(max(asist), 1),
        "n_periodos": len(registros),
        "n_periodos_rango": len(meses_rango) if meses_rango else None,
        "periodos_faltantes": faltantes,
        "desde": desde or None,
        "hasta": hasta or None,
    })


@ingesta_bp.route("/app_ponderado", methods=["POST"])
@login_required
def cargar_app_ponderado():
    """Carga individual de datos de App Ponderado (F-2) con justificación."""
    estudiante_id = request.form.get("estudiante_id")
    periodo = request.form.get("periodo")
    asignatura = request.form.get("asignatura")
    promedio = request.form.get("promedio_notas")
    asistencia = request.form.get("porcentaje_asistencia")
    bitacora = request.form.get("bitacora")
    grupo = request.form.get("grupo", "Intervenido")
    competencia = request.form.get("competencia", "").strip()

    if not all([estudiante_id, periodo, asignatura, promedio, asistencia]):
        flash("Todos los campos de App Ponderado son obligatorios", "error")
        return redirect(url_for("ingesta.index"))

    if competencia:
        bitacora = (bitacora or "") + f"\n[Competencia: {competencia}]"

    registro = RegistroAppPonderado(
        estudiante_id=int(estudiante_id),
        periodo=periodo,
        asignatura=asignatura,
        promedio_notas=float(promedio),
        porcentaje_asistencia=float(asistencia),
        grupo=grupo,
        bitacora=bitacora
    )
    db.session.add(registro)
    db.session.commit()

    flash("Registro de App Ponderado guardado y bitácora actualizada.", "success")
    return redirect(url_for("ingesta.index"))


@ingesta_bp.route("/sige", methods=["POST"])
@login_required
def cargar_sige():
    """Carga de métricas oficiales SIGE (F-3) con justificación."""
    establecimiento_id = 1
    anio = request.form.get("anio")
    mes = request.form.get("mes")
    matricula = request.form.get("matricula_oficial")
    asistencia_validada = request.form.get("asistencia_oficial_validada")
    observaciones = request.form.get("observaciones")

    if not all([anio, mes, matricula, asistencia_validada]):
        flash("Todos los campos SIGE son obligatorios", "error")
        return redirect(url_for("ingesta.index"))

    metrica = MetricaSIGE(
        establecimiento_id=establecimiento_id,
        anio=int(anio),
        mes=int(mes),
        matricula_oficial=int(matricula),
        asistencia_oficial_validada=float(asistencia_validada),
        observaciones=observaciones
    )
    db.session.add(metrica)
    db.session.commit()

    flash("Métricas SIGE guardadas correctamente.", "success")
    return redirect(url_for("ingesta.index"))


@ingesta_bp.route("/participacion", methods=["POST"])
@login_required
def cargar_participacion():
    """Carga de múltiples estudiantes en una acción PME (F-4) y disparo del motor."""
    estudiante_ids = request.form.getlist("estudiantes[]")
    horas_list = request.form.getlist("horas[]")
    accion_id = request.form.get("accion_id")
    horas_default = request.form.get("horas_asistencia", 1.0)
    periodo = request.form.get("periodo")

    if not estudiante_ids or not accion_id or not periodo:
        flash("Debe seleccionar al menos un estudiante, una acción y un período", "error")
        return redirect(url_for("ingesta.index"))

    # Usar horas por estudiante si se proporcionaron, sino usar el valor por defecto
    for i, est_id in enumerate(estudiante_ids):
        if i < len(horas_list) and horas_list[i]:
            try:
                horas = float(horas_list[i])
            except (ValueError, TypeError):
                horas = float(horas_default)
        else:
            horas = float(horas_default)

        participacion = ParticipacionAccion(
            estudiante_id=int(est_id),
            accion_id=int(accion_id),
            periodo=periodo,
            horas_asistencia=horas
        )
        db.session.add(participacion)

    db.session.commit()

    meses = desglosar_periodo(periodo)
    indicador = procesar_indicadores_accion(int(accion_id), periodo)

    if indicador:
        if len(meses) > 1:
            flash(f"Semestre {periodo} desglosado en {len(meses)} meses ({meses[0]} a {meses[-1]}): "
                  f"participación registrada para {len(estudiante_ids)} alumnos. Semáforo: {indicador.estado_semaforo}", "info")
        else:
            flash(f"Motor actualizado para el periodo {periodo}. {len(estudiante_ids)} alumnos cargados. "
                  f"Semáforo: {indicador.estado_semaforo}", "info")
    else:
        if len(meses) > 1:
            flash(f"Participación guardada para el semestre {periodo}, pero no hay datos de "
                  f"notas/mediciones para calcular indicadores.", "warning")
        else:
            flash(f"Participación guardada para el periodo {periodo}. "
                  f"Faltan datos en App Ponderado para calcular indicadores.",
                  "warning")

    return redirect(url_for("ingesta.index"))
# --- Listado de Notas por Curso (nueva vista) ---

@ingesta_bp.route("/listado_notas")
@login_required
def listado_notas():
    """Vista de listado y edición de notas por curso."""
    cursos = Curso.query.order_by(Curso.nombre).all()
    asignaturas = [r[0] for r in db.session.query(RegistroAppPonderado.asignatura).distinct().all()]
    meses = [f"{ANIO_GESTION}-{m:02d}" for m in range(3, 13)]
    return render_template("ingesta/listado_notas.html", cursos=cursos,
                           asignaturas=asignaturas, meses=meses)


@ingesta_bp.route("/api/cursos")
@login_required
def api_cursos():
    """Devuelve la lista de cursos (JSON)."""
    cursos = Curso.query.order_by(Curso.nombre).all()
    return jsonify([{"id": c.id, "nombre": c.nombre, "nivel": c.nivel} for c in cursos])


@ingesta_bp.route("/api/notas_curso")
@login_required
def api_notas_curso():
    """Devuelve los estudiantes de un curso con sus notas por asignatura (JSON)."""
    curso_id = request.args.get("curso_id")
    if not curso_id:
        return jsonify({"error": "curso_id requerido"}), 400
    try:
        cid = int(curso_id)
    except (TypeError, ValueError):
        return jsonify({"error": "curso_id invalido"}), 400

    estudiantes = Estudiante.query.filter_by(curso_id=cid, activo=True).order_by(Estudiante.nombre, Estudiante.apellido).all()

    resultado = []
    for est in estudiantes:
        regs = RegistroAppPonderado.query.filter_by(estudiante_id=est.id).order_by(
            RegistroAppPonderado.asignatura.asc(),
            RegistroAppPonderado.periodo.asc()
        ).all()

        por_asignatura = {}
        for r in regs:
            if r.asignatura not in por_asignatura:
                por_asignatura[r.asignatura] = []
            por_asignatura[r.asignatura].append({
                "id": r.id,
                "periodo": r.periodo,
                "promedio_notas": r.promedio_notas,
                "porcentaje_asistencia": r.porcentaje_asistencia,
                "grupo": r.grupo,
                "bitacora": r.bitacora,
            })

        resultado.append({
            "id": est.id,
            "nombre": est.nombre_completo,
            "curso": est.curso.nombre,
            "notas_por_asignatura": por_asignatura,
        })

    return jsonify(resultado)


@ingesta_bp.route("/api/guardar_nota", methods=["POST"])
@login_required
def api_guardar_nota():
    """Guarda o actualiza una nota de App Ponderado."""
    data = request.get_json(silent=True) or {}
    estudiante_id = data.get("estudiante_id")
    periodo = data.get("periodo")
    asignatura = data.get("asignatura")
    promedio = data.get("promedio_notas")
    asistencia = data.get("porcentaje_asistencia")
    grupo = data.get("grupo", "Intervenido")
    bitacora = data.get("bitacora")
    nota_id = data.get("id")

    if not all([estudiante_id, periodo, asignatura, promedio, asistencia]):
        return jsonify({"error": "Faltan campos obligatorios"}), 400

    try:
        eid = int(estudiante_id)
        nota_val = float(promedio)
        asist_val = float(asistencia)
    except (TypeError, ValueError):
        return jsonify({"error": "Valores numericos invalidos"}), 400

    if nota_id:
        reg = RegistroAppPonderado.query.get(int(nota_id))
        if not reg:
            return jsonify({"error": "Registro no encontrado"}), 404
        reg.periodo = periodo
        reg.asignatura = asignatura
        reg.promedio_notas = nota_val
        reg.porcentaje_asistencia = asist_val
        reg.grupo = grupo
        reg.bitacora = bitacora
        db.session.commit()
        return jsonify({"success": True, "id": reg.id, "accion": "actualizado"})
    else:
        reg = RegistroAppPonderado(
            estudiante_id=eid,
            periodo=periodo,
            asignatura=asignatura,
            promedio_notas=nota_val,
            porcentaje_asistencia=asist_val,
            grupo=grupo,
            bitacora=bitacora,
        )
        db.session.add(reg)
        db.session.commit()
        return jsonify({"success": True, "id": reg.id, "accion": "creado"})


@ingesta_bp.route("/api/eliminar_nota/<int:nota_id>", methods=["POST"])
@login_required
def api_eliminar_nota(nota_id):
    """Elimina un registro de nota."""
    reg = RegistroAppPonderado.query.get(nota_id)
    if not reg:
        return jsonify({"error": "Registro no encontrado"}), 404
    db.session.delete(reg)
    db.session.commit()
    return jsonify({"success": True})


@ingesta_bp.route("/api/estudiantes_con_mediciones")
@login_required
def api_estudiantes_con_mediciones():
    """Devuelve los estudiantes que tienen mediciones de indicadores
    registradas para una acción PME dada y un período específico (JSON)."""
    accion_id = request.args.get("accion_id")
    periodo = request.args.get("periodo")
    if not accion_id:
        return jsonify({"error": "accion_id requerido"}), 400
    try:
        aid = int(accion_id)
    except (TypeError, ValueError):
        return jsonify({"error": "accion_id inválido"}), 400

    defs = DefinicionIndicador.query.filter_by(accion_id=aid, activo=True).all()
    ind_ids = [d.id for d in defs]

    if not ind_ids:
        return jsonify({"estudiantes": []})

    # Filtrar por período si se proporciona
    query = db.session.query(MedicionIndicador.estudiante_id).filter(
        MedicionIndicador.indicador_def_id.in_(ind_ids)
    )
    if periodo:
        query = query.filter(MedicionIndicador.periodo == periodo)

    est_ids = query.distinct().all()
    est_ids = [e[0] for e in est_ids]

    estudiantes = Estudiante.query.filter(
        Estudiante.id.in_(est_ids),
        Estudiante.activo == True
    ).order_by(Estudiante.nombre, Estudiante.apellido).all()

    resultado = []
    for est in estudiantes:
        resultado.append({
            "id": est.id,
            "nombre": est.nombre_completo,
            "curso": est.curso.nombre,
            "curso_id": est.curso_id,
        })

    return jsonify({"estudiantes": resultado})


# --- Mediciones de Indicadores: carga y guardado masivo por período ---

@ingesta_bp.route("/api/mediciones_periodo")
@login_required
def api_mediciones_periodo():
    """Devuelve los estudiantes (filtrados por curso de la acción) con sus
    mediciones existentes para un período y acción dados (JSON)."""
    accion_id = request.args.get("accion_id")
    periodo = request.args.get("periodo")
    incluir_control = request.args.get("incluir_control", "false").lower() == "true"

    if not accion_id or not periodo:
        return jsonify({"error": "accion_id y periodo son requeridos"}), 400

    try:
        aid = int(accion_id)
    except (TypeError, ValueError):
        return jsonify({"error": "accion_id inválido"}), 400

    # Obtener cursos de la acción
    accion = AccionPME.query.get(aid)
    if not accion:
        return jsonify({"error": "Acción no encontrada"}), 404

    curso_objetivo_id = accion.curso_objetivo_id
    curso_control_id = accion.curso_control_id

    # Resolver por legacy si es necesario
    if not curso_objetivo_id and accion.curso_objetivo:
        curso = Curso.query.filter(
            Curso.nombre.ilike(f"%{accion.curso_objetivo.strip().split('-')[0].strip()}%")
        ).first()
        if curso:
            curso_objetivo_id = curso.id

    if not curso_control_id and accion.curso_control:
        curso = Curso.query.filter(
            Curso.nombre.ilike(f"%{accion.curso_control.strip().split('-')[0].strip()}%")
        ).first()
        if curso:
            curso_control_id = curso.id

    # Cursos permitidos
    cursos_permitidos = []
    if curso_objetivo_id:
        cursos_permitidos.append(curso_objetivo_id)
    if incluir_control and curso_control_id:
        cursos_permitidos.append(curso_control_id)

    # Obtener estudiantes filtrados
    if cursos_permitidos:
        estudiantes = Estudiante.query.filter(
            Estudiante.curso_id.in_(cursos_permitidos),
            Estudiante.activo == True
        ).order_by(Estudiante.nombre, Estudiante.apellido).all()
    else:
        estudiantes = Estudiante.query.filter_by(activo=True).order_by(Estudiante.nombre, Estudiante.apellido).all()

    # Obtener indicadores de la acción
    defs = DefinicionIndicador.query.filter_by(accion_id=aid, activo=True).all()
    indicadores = []
    for d in defs:
        indicadores.append({
            "id": d.id,
            "nombre": d.nombre,
            "tipo": d.tipo,
            "descripcion": d.descripcion or "",
            "unidad_medida": d.unidad_medida or "",
            "direccion": d.direccion,
            "linea_base": d.linea_base,
            "meta": d.meta,
            "asignatura": d.asignatura or "Transversal",
        })

    # Obtener mediciones existentes para este período
    mediciones_existentes = MedicionIndicador.query.filter_by(
        periodo=periodo
    ).filter(
        MedicionIndicador.indicador_def_id.in_([d.id for d in defs])
    ).all() if defs else []

    # Determinar asignatura principal de los indicadores (para precargar notas)
    asignatura_principal = None
    for d in defs:
        if d.asignatura and d.asignatura != 'Transversal':
            asignatura_principal = d.asignatura
            break

    # Mapear mediciones por estudiante e indicador
    med_map = {}  # {estudiante_id: {indicador_id: {valor, observacion}}}
    for m in mediciones_existentes:
        if m.estudiante_id not in med_map:
            med_map[m.estudiante_id] = {}
        med_map[m.estudiante_id][m.indicador_def_id] = {
            "valor": m.valor,
            "observacion": m.observacion,
        }

    # Construir resultado
    estudiantes_data = []
    for est in estudiantes:
        est_meds = med_map.get(est.id, {})
        asistio = len(est_meds) > 0

        # Precargar notas de App Ponderado para esta asignatura y período
        notas_info = None
        if asignatura_principal:
            reg = RegistroAppPonderado.query.filter_by(
                estudiante_id=est.id,
                periodo=periodo,
                asignatura=asignatura_principal,
            ).order_by(
                RegistroAppPonderado.fecha_registro.desc(),
                RegistroAppPonderado.id.desc(),
            ).first()
            if reg:
                notas_info = {
                    "promedio_notas": reg.promedio_notas,
                    "porcentaje_asistencia": reg.porcentaje_asistencia,
                }

        estudiantes_data.append({
            "id": est.id,
            "nombre": est.nombre_completo,
            "curso": est.curso.nombre,
            "asistio": asistio,
            "mediciones": est_meds,
            "notas": notas_info,
        })

    return jsonify({
        "indicadores": indicadores,
        "estudiantes": estudiantes_data,
    })


@ingesta_bp.route("/api/guardar_mediciones", methods=["POST"])
@login_required
def api_guardar_mediciones():
    """Guarda mediciones de indicadores para múltiples estudiantes en un período."""
    data = request.get_json(silent=True) or {}
    accion_id = data.get("accion_id")
    periodo = data.get("periodo")
    estudiantes_data = data.get("estudiantes", [])

    if not accion_id or not periodo:
        return jsonify({"error": "accion_id y periodo son requeridos"}), 400

    try:
        aid = int(accion_id)
    except (TypeError, ValueError):
        return jsonify({"error": "accion_id inválido"}), 400

    # Obtener indicadores de la acción
    defs = DefinicionIndicador.query.filter_by(accion_id=aid, activo=True).all()
    ind_ids = [d.id for d in defs]

    guardados = 0
    eliminados = 0

    for est_data in estudiantes_data:
        estudiante_id = est_data.get("estudiante_id")
        asistio = est_data.get("asistio", False)
        mediciones = est_data.get("mediciones", [])
        prom_notas = est_data.get("promedio_notas")
        porc_asist = est_data.get("porcentaje_asistencia")

        if not estudiante_id:
            continue

        try:
            eid = int(estudiante_id)
        except (TypeError, ValueError):
            continue

        if asistio:
            # Guardar/actualizar notas de App Ponderado si se proporcionaron
            if prom_notas is not None and prom_notas != "" and porc_asist is not None and porc_asist != "":
                try:
                    nota_val = float(prom_notas)
                    asist_val = float(porc_asist)
                    # Determinar asignatura principal
                    asignatura_principal = None
                    for d in defs:
                        if d.asignatura and d.asignatura != 'Transversal':
                            asignatura_principal = d.asignatura
                            break
                    if not asignatura_principal:
                        asignatura_principal = "Transversal"
                    # Buscar registro existente
                    reg_existente = RegistroAppPonderado.query.filter_by(
                        estudiante_id=eid,
                        periodo=periodo,
                        asignatura=asignatura_principal,
                    ).first()
                    if reg_existente:
                        reg_existente.promedio_notas = nota_val
                        reg_existente.porcentaje_asistencia = asist_val
                    else:
                        nuevo_reg = RegistroAppPonderado(
                            estudiante_id=eid,
                            periodo=periodo,
                            asignatura=asignatura_principal,
                            promedio_notas=nota_val,
                            porcentaje_asistencia=asist_val,
                            grupo="Intervenido",
                        )
                        db.session.add(nuevo_reg)
                except (TypeError, ValueError):
                    pass

            # Guardar/actualizar mediciones para este estudiante
            for med in mediciones:
                ind_id = med.get("indicador_id")
                valor = med.get("valor")
                observacion = med.get("observacion")

                if not ind_id or valor is None or valor == "":
                    continue

                try:
                    ind_id_int = int(ind_id)
                    valor_float = float(valor)
                except (TypeError, ValueError):
                    continue

                # Buscar medición existente
                med_existente = MedicionIndicador.query.filter_by(
                    indicador_def_id=ind_id_int,
                    estudiante_id=eid,
                    periodo=periodo,
                ).first()

                if med_existente:
                    med_existente.valor = valor_float
                    med_existente.observacion = observacion if observacion else None
                else:
                    nueva = MedicionIndicador(
                        indicador_def_id=ind_id_int,
                        estudiante_id=eid,
                        periodo=periodo,
                        valor=valor_float,
                        observacion=observacion if observacion else None,
                    )
                    db.session.add(nueva)
                guardados += 1
        else:
            # Eliminar mediciones existentes para este estudiante en este período
            MedicionIndicador.query.filter(
                MedicionIndicador.estudiante_id == eid,
                MedicionIndicador.periodo == periodo,
                MedicionIndicador.indicador_def_id.in_(ind_ids)
            ).delete(synchronize_session=False)
            eliminados += 1

    db.session.commit()

    return jsonify({
        "success": True,
        "guardados": guardados,
        "eliminados": eliminados,
    })
