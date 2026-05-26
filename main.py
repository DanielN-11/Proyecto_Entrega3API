from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pymongo import MongoClient, DESCENDING, ASCENDING
from bson import ObjectId
from datetime import datetime
import os

app = FastAPI(title="API Dann-Alpes Reseñas")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://iacademy2.oracle.com",
        "https://apex.oracle.com"
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

client = MongoClient(os.environ["MONGO_URI"])

db = client["ISIS2304C22202610"]

resenas_col = db["resenas"]
votos_col = db["votos_utilidad"]


def object_id(id_str: str):
    try:
        return ObjectId(id_str)
    except Exception:
        raise HTTPException(status_code=400, detail="ID inválido")


def convertir_documento(obj):
    if isinstance(obj, ObjectId):
        return str(obj)

    if isinstance(obj, datetime):
        return obj.isoformat()

    if isinstance(obj, list):
        return [convertir_documento(item) for item in obj]

    if isinstance(obj, dict):
        return {key: convertir_documento(value) for key, value in obj.items()}

    return obj


def limpiar_id(doc):
    return convertir_documento(doc)


def limpiar_lista(docs):
    return [convertir_documento(doc) for doc in docs]

@app.get("/")
def inicio():
    return {
        "estado": "API Dann-Alpes funcionando correctamente",
        "colecciones": ["resenas", "votos_utilidad"]
    }

@app.options("/{path:path}")
def options_handler(path: str):
    return {"message": "OK"}

# ============================================================
# RF4 - Consultar reseñas públicas de un hotel
# ============================================================

@app.get("/hoteles/{id_hotel}/resenas")
def consultar_resenas_hotel(
    id_hotel: int,
    ordenar_por: str = Query("fecha", enum=["fecha", "utilidad"]),
    pagina: int = 1,
    limite: int = 10
):
    sort_field = "fecha_creacion" if ordenar_por == "fecha" else "conteo_utilidad"
    skip = (pagina - 1) * limite

    resenas = list(
        resenas_col.find(
            {
                "id_hotel": id_hotel,
                "estado": "publicada"
            }
        )
        .sort([
            ("destacada", DESCENDING),
            (sort_field, DESCENDING)
        ])
        .skip(skip)
        .limit(limite)
    )

    return limpiar_lista(resenas)


# ============================================================
# RF1 - Crear reseña
# ============================================================

@app.post("/resenas")
def crear_resena(datos: dict):
    campos_obligatorios = [
        "id_reserva",
        "id_cliente",
        "id_hotel",
        "nombre_hotel",
        "id_ciudad",
        "nombre_ciudad",
        "calificacion",
        "texto"
    ]

    for campo in campos_obligatorios:
        if campo not in datos:
            raise HTTPException(status_code=400, detail=f"Falta el campo obligatorio: {campo}")

    if not (1 <= int(datos["calificacion"]) <= 5):
        raise HTTPException(status_code=400, detail="La calificación debe estar entre 1 y 5")

    existente = resenas_col.find_one({
        "id_reserva": int(datos["id_reserva"]),
        "id_cliente": str(datos["id_cliente"]),
        "estado": {"$ne": "eliminada"}
    })

    if existente:
        raise HTTPException(
            status_code=409,
            detail="Esta reserva ya tiene una reseña registrada"
        )

    ahora = datetime.utcnow()

    nueva_resena = {
        "id_reserva": int(datos["id_reserva"]),
        "id_cliente": str(datos["id_cliente"]),
        "id_hotel": int(datos["id_hotel"]),
        "nombre_hotel": str(datos["nombre_hotel"]),
        "id_ciudad": int(datos["id_ciudad"]),
        "nombre_ciudad": str(datos["nombre_ciudad"]),
        "calificacion": int(datos["calificacion"]),
        "texto": str(datos["texto"]),
        "fecha_creacion": ahora,
        "fecha_actualizacion": ahora,
        "estado": "publicada",
        "destacada": False,
        "conteo_utilidad": 0,
        "respuesta_administrador": None
    }

    resultado = resenas_col.insert_one(nueva_resena)
    nueva_resena["_id"] = str(resultado.inserted_id)

    return {
        "mensaje": "Reseña creada correctamente",
        "resena": limpiar_id(nueva_resena)
    }


# ============================================================
# RF2 - Editar reseña
# ============================================================

@app.put("/resenas/{id_resena}")
def editar_resena(id_resena: str, datos: dict):
    oid = object_id(id_resena)

    actualizacion = {}

    if "texto" in datos:
        actualizacion["texto"] = datos["texto"]

    if "calificacion" in datos:
        if not (1 <= int(datos["calificacion"]) <= 5):
            raise HTTPException(status_code=400, detail="La calificación debe estar entre 1 y 5")
        actualizacion["calificacion"] = int(datos["calificacion"])

    if not actualizacion:
        raise HTTPException(status_code=400, detail="No hay campos para actualizar")

    actualizacion["fecha_actualizacion"] = datetime.utcnow()

    resultado = resenas_col.update_one(
        {"_id": oid, "estado": {"$ne": "eliminada"}},
        {"$set": actualizacion}
    )

    if resultado.matched_count == 0:
        raise HTTPException(status_code=404, detail="Reseña no encontrada")

    return {"mensaje": "Reseña actualizada correctamente"}


# ============================================================
# RF3 - Eliminar reseña por cliente
# ============================================================

@app.delete("/resenas/{id_resena}")
def eliminar_resena_cliente(id_resena: str):
    oid = object_id(id_resena)

    resultado = resenas_col.update_one(
        {"_id": oid},
        {
            "$set": {
                "estado": "eliminada",
                "fecha_actualizacion": datetime.utcnow()
            }
        }
    )

    if resultado.matched_count == 0:
        raise HTTPException(status_code=404, detail="Reseña no encontrada")

    return {"mensaje": "Reseña eliminada correctamente"}


# ============================================================
# RF5 - Marcar reseña como útil
# ============================================================

@app.post("/resenas/{id_resena}/util")
def marcar_resena_util(id_resena: str, datos: dict):
    oid = object_id(id_resena)

    if "id_usuario" not in datos:
        raise HTTPException(status_code=400, detail="Falta id_usuario")

    voto_existente = votos_col.find_one({
        "id_resena": id_resena,
        "id_usuario": datos["id_usuario"]
    })

    if voto_existente:
        raise HTTPException(status_code=409, detail="El usuario ya marcó esta reseña como útil")

    voto = {
        "id_resena": id_resena,
        "id_usuario": datos["id_usuario"],
        "fecha_voto": datetime.utcnow()
    }

    votos_col.insert_one(voto)

    resenas_col.update_one(
        {"_id": oid},
        {"$inc": {"conteo_utilidad": 1}}
    )

    voto.pop("_id", None)

    return {
        "mensaje": "Voto de utilidad registrado",
        "voto": limpiar_id(voto)
    }


# ============================================================
# RF6 - Historial de reseñas propias
# ============================================================

@app.get("/clientes/{id_cliente}/resenas")
def historial_resenas_cliente(
    id_cliente: str,
    ordenar_por: str = Query("fecha", enum=["fecha", "hotel"])
):
    sort = [("fecha_creacion", DESCENDING)]

    if ordenar_por == "hotel":
        sort = [("nombre_hotel", ASCENDING)]

    resenas = list(
        resenas_col.find(
            {"id_cliente": id_cliente}
        ).sort(sort)
    )

    return limpiar_lista(resenas)


# ============================================================
# RF7 - Responder reseña por administrador
# ============================================================

@app.put("/admin/resenas/{id_resena}/respuesta")
def responder_resena(id_resena: str, datos: dict):
    oid = object_id(id_resena)

    if "id_admin" not in datos or "texto" not in datos:
        raise HTTPException(status_code=400, detail="Faltan id_admin o texto")

    ahora = datetime.utcnow()

    respuesta = {
        "id_admin": datos["id_admin"],
        "texto": datos["texto"],
        "fecha_publicacion": ahora,
        "fecha_actualizacion": ahora
    }

    resena_actual = resenas_col.find_one({"_id": oid})

    if not resena_actual:
        raise HTTPException(status_code=404, detail="Reseña no encontrada")

    if resena_actual.get("respuesta_administrador"):
        respuesta["fecha_publicacion"] = resena_actual["respuesta_administrador"].get(
            "fecha_publicacion",
            ahora
        )

    resultado = resenas_col.update_one(
        {"_id": oid},
        {"$set": {"respuesta_administrador": respuesta}}
    )

    if resultado.matched_count == 0:
        raise HTTPException(status_code=404, detail="Reseña no encontrada")

    return {
        "mensaje": "Respuesta del administrador guardada correctamente",
        "respuesta": limpiar_id(respuesta)
    }


# ============================================================
# RF8 - Eliminar / moderar reseña por administrador
# ============================================================

@app.put("/admin/resenas/{id_resena}/eliminar")
def eliminar_resena_admin(id_resena: str):
    oid = object_id(id_resena)

    resultado = resenas_col.update_one(
        {"_id": oid},
        {
            "$set": {
                "estado": "eliminada",
                "fecha_actualizacion": datetime.utcnow()
            }
        }
    )

    if resultado.matched_count == 0:
        raise HTTPException(status_code=404, detail="Reseña no encontrada")

    return {"mensaje": "Reseña eliminada/moderada por administrador"}


# ============================================================
# RF9 - Destacar reseña
# Solo una reseña destacada por hotel
# ============================================================

@app.put("/admin/resenas/{id_resena}/destacar")
def destacar_resena(id_resena: str):
    oid = object_id(id_resena)

    resena = resenas_col.find_one({"_id": oid})

    if not resena:
        raise HTTPException(status_code=404, detail="Reseña no encontrada")

    id_hotel = resena["id_hotel"]

    resenas_col.update_many(
        {"id_hotel": id_hotel},
        {"$set": {"destacada": False}}
    )

    resenas_col.update_one(
        {"_id": oid},
        {"$set": {"destacada": True}}
    )

    return {"mensaje": "Reseña destacada correctamente"}


# ============================================================
# RFC1 - Top hoteles por calificación
# ============================================================

@app.get("/reportes/top-hoteles")
def top_hoteles(
    fecha_inicio: str = "2026-01-01",
    fecha_fin: str = "2026-12-31"
):
    inicio = datetime.fromisoformat(fecha_inicio)
    fin = datetime.fromisoformat(fecha_fin)

    pipeline = [
        {
            "$match": {
                "estado": "publicada",
                "fecha_creacion": {
                    "$gte": inicio,
                    "$lte": fin
                }
            }
        },
        {
            "$group": {
                "_id": "$id_hotel",
                "nombre_hotel": {"$first": "$nombre_hotel"},
                "calificacion_promedio": {"$avg": "$calificacion"},
                "total_resenas": {"$sum": 1}
            }
        },
        {
            "$sort": {
                "calificacion_promedio": -1,
                "total_resenas": -1
            }
        },
        {
            "$limit": 10
        }
    ]

    resultado = list(resenas_col.aggregate(pipeline))

    for doc in resultado:
        doc["id_hotel"] = doc.pop("_id")
        doc["calificacion_promedio"] = round(doc["calificacion_promedio"], 2)

    return limpiar_lista(resultado)


# ============================================================
# RFC2 - Evolución reputación hotel
# ============================================================

@app.get("/reportes/hoteles/{id_hotel}/evolucion")
def evolucion_hotel(id_hotel: int, anio: int = 2026):
    inicio = datetime(anio, 1, 1)
    fin = datetime(anio, 12, 31, 23, 59, 59)

    pipeline = [
        {
            "$match": {
                "id_hotel": id_hotel,
                "estado": "publicada",
                "fecha_creacion": {
                    "$gte": inicio,
                    "$lte": fin
                }
            }
        },
        {
            "$group": {
                "_id": {
                    "anio": {"$year": "$fecha_creacion"},
                    "mes": {"$month": "$fecha_creacion"}
                },
                "calificacion_promedio": {"$avg": "$calificacion"},
                "total_resenas_mes": {"$sum": 1}
            }
        },
        {
            "$sort": {
                "_id.anio": 1,
                "_id.mes": 1
            }
        },
        {
            "$project": {
                "_id": 0,
                "anio": "$_id.anio",
                "mes": "$_id.mes",
                "calificacion_promedio": {
                    "$round": ["$calificacion_promedio", 2]
                },
                "total_resenas_mes": 1
            }
        }
    ]

    return list(resenas_col.aggregate(pipeline))


# ============================================================
# RFC3 - Perfil comparativo de hoteles por ciudad
# ============================================================

@app.get("/reportes/ciudades/{id_ciudad}/perfil")
def perfil_ciudad(id_ciudad: int):
    pipeline = [
        {
            "$match": {
                "id_ciudad": id_ciudad,
                "estado": "publicada"
            }
        },
        {
            "$group": {
                "_id": "$id_hotel",
                "nombre_hotel": {"$first": "$nombre_hotel"},
                "nombre_ciudad": {"$first": "$nombre_ciudad"},
                "calificacion_promedio": {"$avg": "$calificacion"},
                "total_resenas": {"$sum": 1},
                "resenas_con_respuesta": {
                    "$sum": {
                        "$cond": [
                            {"$ne": ["$respuesta_administrador", None]},
                            1,
                            0
                        ]
                    }
                },
                "resenas_destacadas": {
                    "$sum": {
                        "$cond": [
                            {"$eq": ["$destacada", True]},
                            1,
                            0
                        ]
                    }
                }
            }
        },
        {
            "$project": {
                "_id": 0,
                "id_hotel": "$_id",
                "nombre_hotel": 1,
                "nombre_ciudad": 1,
                "calificacion_promedio": {
                    "$round": ["$calificacion_promedio", 2]
                },
                "total_resenas": 1,
                "porcentaje_resenas_con_respuesta": {
                    "$round": [
                        {
                            "$multiply": [
                                {
                                    "$divide": [
                                        "$resenas_con_respuesta",
                                        "$total_resenas"
                                    ]
                                },
                                100
                            ]
                        },
                        2
                    ]
                },
                "porcentaje_resenas_destacadas": {
                    "$round": [
                        {
                            "$multiply": [
                                {
                                    "$divide": [
                                        "$resenas_destacadas",
                                        "$total_resenas"
                                    ]
                                },
                                100
                            ]
                        },
                        2
                    ]
                }
            }
        },
        {
            "$group": {
                "_id": "$nombre_ciudad",
                "promedio_ciudad": {"$avg": "$calificacion_promedio"},
                "hoteles": {
                    "$push": {
                        "id_hotel": "$id_hotel",
                        "nombre_hotel": "$nombre_hotel",
                        "calificacion_promedio": "$calificacion_promedio",
                        "total_resenas": "$total_resenas",
                        "porcentaje_resenas_con_respuesta": "$porcentaje_resenas_con_respuesta",
                        "porcentaje_resenas_destacadas": "$porcentaje_resenas_destacadas"
                    }
                }
            }
        },
        {
            "$unwind": "$hoteles"
        },
        {
            "$project": {
                "_id": 0,
                "ciudad": "$_id",
                "promedio_ciudad": {
                    "$round": ["$promedio_ciudad", 2]
                },
                "id_hotel": "$hoteles.id_hotel",
                "nombre_hotel": "$hoteles.nombre_hotel",
                "calificacion_promedio": "$hoteles.calificacion_promedio",
                "total_resenas": "$hoteles.total_resenas",
                "porcentaje_resenas_con_respuesta": "$hoteles.porcentaje_resenas_con_respuesta",
                "porcentaje_resenas_destacadas": "$hoteles.porcentaje_resenas_destacadas",
                "por_debajo_promedio_ciudad": {
                    "$lt": [
                        "$hoteles.calificacion_promedio",
                        "$promedio_ciudad"
                    ]
                }
            }
        },
        {
            "$sort": {
                "calificacion_promedio": 1
            }
        }
    ]

    return list(resenas_col.aggregate(pipeline))
