import enum
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, Numeric, String, Text, UniqueConstraint, false, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

TITULO_OT_MAX = 60


class EstadoTarea(str, enum.Enum):
    PARA_INICIAR = "PARA_INICIAR"
    EN_PROCESO = "EN_PROCESO"
    PAUSADO = "PAUSADO"
    PENDIENTE_OK = "PENDIENTE_OK"
    FINALIZADO = "FINALIZADO"
    APROBADO = "APROBADO"
    ANULADA = "ANULADA"


class EstadoFacturacion(str, enum.Enum):
    SIN_FACTURAR = "SIN_FACTURAR"
    PARA_FACTURAR = "PARA_FACTURAR"
    FALTA_OK_CLIENTE = "FALTA_OK_CLIENTE"
    FACTURADO = "FACTURADO"
    NO_CORRESPONDE = "NO_CORRESPONDE"
    # Cerrada: ya facturada. A mano no se puede elegir ni sacar.
    CERRADO = "CERRADO"


class EstadoOtInterna(str, enum.Enum):
    ABIERTA = "ABIERTA"
    CERRADA = "CERRADA"


class TipoItem(str, enum.Enum):
    """Tipo de servicio de un ítem del presupuesto (como los rubros de Advertys)."""

    PROPIA = "PROPIA"  # sale del tarifario (artículo con precio modificable)
    FEE = "FEE"  # abono de la agencia
    TERCEROS = "TERCEROS"  # lo hace un proveedor: tiene costo, markup y margen


class EstadoPresupuesto(str, enum.Enum):
    BORRADOR = "BORRADOR"
    EN_ODOO = "EN_ODOO"  # ya creado como presupuesto (sale.order) en Odoo


class EstadoMail(str, enum.Enum):
    BORRADOR = "BORRADOR"
    ENVIADO = "ENVIADO"
    ERROR = "ERROR"
    # envío diferido: lo manda despachar_programados() (app/routers/mail.py)
    # cuando llega programado_para, desde la cuenta de `remitente`
    PROGRAMADO = "PROGRAMADO"


class RolUsuario(str, enum.Enum):
    MIEMBRO = "MIEMBRO"
    APROBADOR_FACTURACION = "APROBADOR_FACTURACION"
    ADMIN = "ADMIN"


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    nombre: Mapped[str] = mapped_column(String(120))
    rol: Mapped[RolUsuario] = mapped_column(default=RolUsuario.MIEMBRO)
    activo: Mapped[bool] = mapped_column(default=True)
    ultimo_login: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # "Conectar Gmail" (ver gmail_client.py): refresh token con scope
    # gmail.send de la propia cuenta, cifrado con MAIL_TOKEN_ENC_KEY. None =
    # todavía no conectó (o se revocó) y no puede mandar mails de tareas.
    gmail_refresh_token_enc: Mapped[str | None] = mapped_column(Text)
    gmail_conectado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Cliente(Base):
    __tablename__ = "clientes"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(80), unique=True)
    # Desactivado = solo lectura: sale del selector del sidebar y no admite
    # cambios (ver app/cliente_ctx.py), pero su historial queda consultable.
    activo: Mapped[bool] = mapped_column(default=True, server_default="true")
    # Primer número de la secuencia de OT internas de este anunciante; cada
    # anunciante numera por su cuenta (2026-10-14) y la secuencia sigue desde
    # el mayor entre esto y la última OT ya cargada.
    numero_ot_inicial: Mapped[int | None]
    # res.partner de Odoo al que se le arman los presupuestos de este cliente
    # (2026-12-02, solo en la copia ot-odoo). Se elige una vez desde el
    # presupuesto; los nombres de acá ("ALUAR") no coinciden con los de Odoo.
    odoo_partner_id: Mapped[int | None]

    ots: Mapped[list["OtInterna"]] = relationship(back_populates="cliente")


class TipoTarea(Base):
    __tablename__ = "tipos_tarea"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(40), unique=True)


class Responsable(Base):
    __tablename__ = "responsables"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(80), unique=True)
    activo: Mapped[bool] = mapped_column(default=True)
    mail: Mapped[str | None] = mapped_column(String(200))


class OtInterna(Base):
    __tablename__ = "ot_interna"
    # El número se repite entre anunciantes (cada uno tiene su secuencia,
    # 2026-10-14): es único solo dentro del mismo cliente.
    __table_args__ = (UniqueConstraint("cliente_id", "numero_interno", name="uq_ot_interna_cliente_numero"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    numero_interno: Mapped[str] = mapped_column(String(20))
    # Título corto para identificarla (obligatorio al crear una nueva desde la
    # sheet de tarea; las OT anteriores al 2026-10-14 pueden no tenerlo).
    titulo: Mapped[str | None] = mapped_column(String(TITULO_OT_MAX))
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"))
    fecha_apertura: Mapped[date | None] = mapped_column(Date)
    estado: Mapped[EstadoOtInterna] = mapped_column(
        default=EstadoOtInterna.ABIERTA
    )

    cliente: Mapped["Cliente"] = relationship(back_populates="ots")
    tareas: Mapped[list["Tarea"]] = relationship(back_populates="ot_interna")


class Presupuesto(Base):
    """Presupuesto armado desde tareas listas para facturar. Los items se
    cargan acá (el Google Sheet de items del Estimado deja de usarse) y al
    enviarlo se crea como presupuesto (sale.order) en Odoo, que guarda el ID
    de este presupuesto en `aleste_ref` para no duplicar si se reintenta."""

    __tablename__ = "presupuestos"

    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"))
    titulo: Mapped[str | None] = mapped_column(String(200))
    notas: Mapped[str | None] = mapped_column(Text)
    estado: Mapped[EstadoPresupuesto] = mapped_column(default=EstadoPresupuesto.BORRADOR)
    odoo_order_id: Mapped[int | None]
    odoo_name: Mapped[str | None] = mapped_column(String(40))
    enviado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Lo que la app lee de Odoo después de enviar (plan 1.6, app/sync_odoo.py):
    # estado del sale.order (draft/sent/sale/cancel, o "inexistente" si lo
    # borraron), números de las facturas posteadas y cuándo se leyó.
    odoo_estado: Mapped[str | None] = mapped_column(String(20))
    odoo_facturas: Mapped[str | None] = mapped_column(Text)
    odoo_sincronizado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    creado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    cliente: Mapped["Cliente"] = relationship()
    creado_por: Mapped["Usuario | None"] = relationship()
    items: Mapped[list["PresupuestoItem"]] = relationship(
        back_populates="presupuesto", cascade="all, delete-orphan", order_by="PresupuestoItem.orden, PresupuestoItem.id"
    )


class PresupuestoItem(Base):
    __tablename__ = "presupuesto_items"
    # Una tarea entra en un solo presupuesto (varios NULL sí: items sueltos).
    __table_args__ = (UniqueConstraint("tarea_id", name="uq_presupuesto_item_tarea"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    presupuesto_id: Mapped[int] = mapped_column(ForeignKey("presupuestos.id", ondelete="CASCADE"))
    tarea_id: Mapped[int | None] = mapped_column(ForeignKey("tareas.id"))
    # OT interna a la que se imputa el ítem (cuenta analítica en Odoo). Los
    # ítems de tarea la heredan; fee y terceros cargados a mano la eligen.
    ot_interna_id: Mapped[int | None] = mapped_column(ForeignKey("ot_interna.id"))
    orden: Mapped[int] = mapped_column(default=0, server_default="0")
    descripcion: Mapped[str] = mapped_column(Text)
    cantidad: Mapped[float] = mapped_column(Numeric(12, 2), default=1, server_default="1")
    precio_unitario: Mapped[float] = mapped_column(Numeric(14, 2), default=0, server_default="0")
    # Links opcionales a los trabajos realizados, uno por línea.
    links_trabajos: Mapped[str | None] = mapped_column(Text)
    tipo: Mapped[TipoItem] = mapped_column(default=TipoItem.PROPIA, server_default="PROPIA")
    # PROPIA: artículo del tarifario (producto de Odoo). El nombre se guarda
    # aparte por si Odoo no responde al mostrar el presupuesto.
    articulo_odoo_id: Mapped[int | None]
    articulo_nombre: Mapped[str | None] = mapped_column(String(200))
    # TERCEROS: quién lo hace y cuánto cuesta (unitario). El precio de venta es
    # `precio_unitario`; markup y margen se calculan.
    proveedor_odoo_id: Mapped[int | None]
    proveedor_nombre: Mapped[str | None] = mapped_column(String(200))
    costo_unitario: Mapped[float | None] = mapped_column(Numeric(14, 2))
    # Línea del sale.order en Odoo (se guarda al enviar) y si ya está facturada
    # completa con facturas POSTEADAS (neto de notas de crédito). Plan 1.6.
    odoo_line_id: Mapped[int | None]
    odoo_facturado: Mapped[bool] = mapped_column(default=False, server_default=false())
    # Números de las facturas (y NC) posteadas de esa línea: se muestran en la tarea.
    odoo_facturas: Mapped[str | None] = mapped_column(Text)

    presupuesto: Mapped["Presupuesto"] = relationship(back_populates="items")
    tarea: Mapped["Tarea | None"] = relationship()
    ot_interna: Mapped["OtInterna | None"] = relationship()

    @property
    def importe(self):
        return (self.cantidad or 0) * (self.precio_unitario or 0)

    @property
    def margen(self):
        """Ganancia del ítem (precio - costo) x cantidad; None si no hay costo
        (solo los ítems de terceros tienen costo)."""
        if self.tipo != TipoItem.TERCEROS or self.costo_unitario is None:
            return None
        return ((self.precio_unitario or 0) - self.costo_unitario) * (self.cantidad or 0)

    @property
    def margen_pct(self):
        """Margen sobre el precio de venta, en %; None si no hay costo o precio."""
        if self.margen is None or not self.importe:
            return None
        return self.margen / self.importe * 100


class Tarea(Base):
    __tablename__ = "tareas"

    id: Mapped[int] = mapped_column(primary_key=True)
    ot_interna_id: Mapped[int | None] = mapped_column(ForeignKey("ot_interna.id"))
    ot_ambigua: Mapped[str | None] = mapped_column(String(60))
    fecha_pedido: Mapped[date | None] = mapped_column(Date)
    # Opcional, para seguimiento: la tabla de Tareas marca las vencidas y las
    # que vencen pronto (ver viewmodels.estado_vencimiento).
    fecha_vencimiento: Mapped[date | None] = mapped_column(Date)
    detalle: Mapped[str] = mapped_column(Text)
    pedido_por: Mapped[str | None] = mapped_column(String(80))
    # Uno o más vínculos (Drive u otros), uno por línea — ver viewmodels.links_de.
    link_drive: Mapped[str | None] = mapped_column(Text)
    presupuestado: Mapped[bool | None] = mapped_column()
    # Ítem del presupuesto donde está esta tarea (a lo sumo uno: tarea_id es
    # único). Solo lectura; sirve para bloquear "Anular".
    presupuesto_item: Mapped["PresupuestoItem | None"] = relationship(
        viewonly=True, uselist=False, lazy="selectin"
    )
    estado_tarea: Mapped[EstadoTarea | None] = mapped_column()
    estado_facturacion: Mapped[EstadoFacturacion] = mapped_column(
        default=EstadoFacturacion.SIN_FACTURAR
    )
    fila_sheet_original: Mapped[int | None] = mapped_column()
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    ot_interna: Mapped["OtInterna | None"] = relationship(back_populates="tareas")
    tipos: Mapped[list["TareaTipoTarea"]] = relationship(
        back_populates="tarea", cascade="all, delete-orphan"
    )
    responsables: Mapped[list["TareaResponsable"]] = relationship(
        back_populates="tarea", cascade="all, delete-orphan"
    )
    mails: Mapped[list["TareaMail"]] = relationship(
        back_populates="tarea", cascade="all, delete-orphan", order_by="TareaMail.enviado_en.desc()"
    )


class TareaTipoTarea(Base):
    __tablename__ = "tarea_tipos_tarea"

    tarea_id: Mapped[int] = mapped_column(ForeignKey("tareas.id"), primary_key=True)
    tipo_tarea_id: Mapped[int] = mapped_column(
        ForeignKey("tipos_tarea.id"), primary_key=True
    )

    tarea: Mapped["Tarea"] = relationship(back_populates="tipos")
    tipo_tarea: Mapped["TipoTarea"] = relationship()


class TareaResponsable(Base):
    __tablename__ = "tarea_responsables"
    __table_args__ = (UniqueConstraint("tarea_id", "responsable_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tarea_id: Mapped[int] = mapped_column(ForeignKey("tareas.id"))
    responsable_id: Mapped[int] = mapped_column(ForeignKey("responsables.id"))

    tarea: Mapped["Tarea"] = relationship(back_populates="responsables")
    responsable: Mapped["Responsable"] = relationship()


class TareaMail(Base):
    """Registro de cada mail redactado y mandado a los responsables de una
    tarea — queda guardado el cuerpo completo, no solo que "se mandó"."""

    __tablename__ = "tarea_mails"

    id: Mapped[int] = mapped_column(primary_key=True)
    tarea_id: Mapped[int] = mapped_column(ForeignKey("tareas.id"))
    destinatarios: Mapped[str] = mapped_column(String(500))
    asunto: Mapped[str] = mapped_column(String(300))
    cuerpo: Mapped[str] = mapped_column(Text)
    estado: Mapped[EstadoMail] = mapped_column(default=EstadoMail.ENVIADO)
    error_detalle: Mapped[str | None] = mapped_column(Text)
    gmail_message_id: Mapped[str | None] = mapped_column(String(100))
    # para encadenar mails siguientes de la misma tarea: threadId de Gmail y
    # el Message-ID RFC 5322 (encabezado) que generamos nosotros al enviar.
    gmail_thread_id: Mapped[str | None] = mapped_column(String(100))
    rfc_message_id: Mapped[str | None] = mapped_column(String(255))
    # cuenta desde la que salió (el usuario logueado). El threadId de Gmail
    # es de la casilla del remitente: solo sirve para encadenar desde la misma.
    remitente: Mapped[str | None] = mapped_column(String(200))
    # solo PROGRAMADO: cuándo mandarlo (UTC) y si va colgado del último mail
    # enviado de la tarea (la cadena se resuelve al despachar, no al programar)
    programado_para: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    misma_cadena: Mapped[bool] = mapped_column(default=False, server_default="false")
    enviado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    tarea: Mapped["Tarea"] = relationship(back_populates="mails")
