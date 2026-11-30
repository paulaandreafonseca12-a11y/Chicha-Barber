from datetime import date, datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
import os
import json

from django.test import RequestFactory, SimpleTestCase

from chat_ia.ai_service import DEFAULT_GROQ_MODEL, obtener_respuesta_ia
from chat_ia.contexto_adm import obtener_contexto_admin
from chat_ia.contexto_barbero import obtener_contexto_barbero
from chat_ia.views import construir_contexto_dinamico, vista_chat_admin, vista_chat_ia
from chat_ia.manual_cliente import MANUAL_USUARIO_CLIENTE
from chat_ia.manual_administrador import MANUAL_USUARIO_ADMINISTRADOR


class QuerySetFalso(list):
	def exists(self):
		return bool(self)

	def filter(self, *args, **kwargs):
		return self

	def select_related(self, *fields):
		return self

	def order_by(self, *fields):
		return self


class SessionFalsa(dict):
	modified = False


class ObtenerRespuestaIATests(SimpleTestCase):
	@patch("chat_ia.ai_service.Groq")
	def test_usa_modelo_disponible_por_defecto(self, groq_mock):
		groq_mock.return_value.chat.completions.create.return_value = SimpleNamespace(
			choices=[SimpleNamespace(message=SimpleNamespace(content="Hola"))]
		)

		with patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}, clear=True):
			respuesta = obtener_respuesta_ia("Hola")

		self.assertEqual(respuesta, "Hola")
		self.assertEqual(
			groq_mock.return_value.chat.completions.create.call_args.kwargs["model"],
			DEFAULT_GROQ_MODEL,
		)

	@patch("chat_ia.ai_service.Groq")
	def test_permite_configurar_modelo_por_entorno(self, groq_mock):
		groq_mock.return_value.chat.completions.create.return_value = SimpleNamespace(
			choices=[SimpleNamespace(message=SimpleNamespace(content="Hola"))]
		)

		with patch.dict(
			os.environ,
			{"GROQ_API_KEY": "test-key", "GROQ_MODEL": "modelo-configurado"},
			clear=True,
		):
			obtener_respuesta_ia("Hola")

		self.assertEqual(
			groq_mock.return_value.chat.completions.create.call_args.kwargs["model"],
			"modelo-configurado",
		)

	@patch("chat_ia.ai_service.Groq")
	def test_permite_reemplazar_el_prompt_base(self, groq_mock):
		groq_mock.return_value.chat.completions.create.return_value = SimpleNamespace(
			choices=[SimpleNamespace(message=SimpleNamespace(content="Respuesta"))]
		)

		with patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}, clear=True):
			obtener_respuesta_ia("Pregunta", system_prompt_base="Contexto administrativo")

		mensajes = groq_mock.return_value.chat.completions.create.call_args.kwargs["messages"]
		self.assertEqual(mensajes[0]["content"], "Contexto administrativo")

	@patch("chat_ia.ai_service.Groq")
	def test_retorna_mensaje_si_el_servicio_no_devuelve_choices(self, groq_mock):
		groq_mock.return_value.chat.completions.create.return_value = SimpleNamespace(choices=[])

		with patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}, clear=True):
			respuesta = obtener_respuesta_ia("Hola")

		self.assertEqual(respuesta, "❌ El servicio no devolvió una respuesta.")


class VistaChatAdminTests(SimpleTestCase):
	def setUp(self):
		self.factory = RequestFactory()

	def test_rechaza_clientes(self):
		request = self.factory.get("/chat/administracion/")
		request.user = SimpleNamespace(is_authenticated=True, rol="cliente")

		respuesta = vista_chat_admin(request)

		self.assertEqual(respuesta.status_code, 403)

	@patch("chat_ia.views.obtener_respuesta_ia", return_value="Respuesta administrativa")
	@patch("chat_ia.views.obtener_contexto_admin", return_value="Solo contexto administrativo")
	def test_envia_contexto_admin_y_usa_historial_separado(self, contexto_mock, respuesta_mock):
		request = self.factory.post(
			"/chat/administracion/",
			{"pregunta": "¿Cómo reviso el inventario?"},
		)
		request.user = SimpleNamespace(is_authenticated=True, rol="admin")
		request.session = SessionFalsa({
			"chat_admin": [
				{"rol": "ia", "texto": "Hola"},
				{"rol": "user", "texto": "¿Cómo entro?"},
				{"rol": "ia", "texto": "Desde el menú"},
			],
		})

		respuesta = vista_chat_admin(request)

		self.assertEqual(respuesta.status_code, 200)
		respuesta_mock.assert_called_once_with(
			"¿Cómo reviso el inventario?",
			historial=[
				{"role": "assistant", "content": "Hola"},
				{"role": "user", "content": "¿Cómo entro?"},
				{"role": "assistant", "content": "Desde el menú"},
			],
			system_prompt_base="Solo contexto administrativo",
		)
		self.assertIn("chat_admin", request.session)
		self.assertNotIn("chat", request.session)
		contexto_mock.assert_called_once_with()

	@patch("chat_ia.views.obtener_respuesta_ia", return_value="Respuesta para barbero")
	@patch("chat_ia.views.obtener_contexto_barbero", return_value="Solo agenda propia")
	def test_barbero_usa_contexto_y_conversacion_separados(
		self,
		contexto_mock,
		respuesta_mock,
	):
		request = self.factory.post(
			"/chat/administracion/",
			{"pregunta": "¿Qué citas tengo?"},
		)
		request.user = SimpleNamespace(is_authenticated=True, rol="barbero")
		request.session = SessionFalsa()

		respuesta = vista_chat_admin(request)

		self.assertEqual(respuesta.status_code, 200)
		contexto_mock.assert_called_once_with(request.user)
		respuesta_mock.assert_called_once_with(
			"¿Qué citas tengo?",
			historial=[{
				"role": "assistant",
				"content": "¡Hola! Soy ChichaBot, tu asistente para tu agenda de barbero. Puedo ayudarte a consultar tus citas, tus turnos disponibles y las opciones de tu agenda.",
			}],
			system_prompt_base="Solo agenda propia",
		)
		self.assertIn("chat_barbero", request.session)
		self.assertNotIn("chat_admin", request.session)
		self.assertIn("agenda de barbero", request.session["chat_barbero"][0]["texto"])


class VistaChatClienteTests(SimpleTestCase):
	@patch("chat_ia.views.obtener_respuesta_ia", return_value="Respuesta al cliente")
	@patch("chat_ia.views.construir_contexto_dinamico", return_value="Manual de cliente")
	def test_procesa_pregunta_y_retorna_respuesta(self, contexto_mock, respuesta_mock):
		request = RequestFactory().post("/chat/", {"pregunta": "¿Cómo reservo?"})
		request.session = SessionFalsa()

		respuesta = vista_chat_ia(request)

		self.assertEqual(respuesta.status_code, 200)
		self.assertEqual(
			json.loads(respuesta.content)["nuevo_mensaje"],
			"Respuesta al cliente",
		)
		respuesta_mock.assert_called_once_with(
			"¿Cómo reservo?",
			historial=[{
				"role": "assistant",
				"content": "¡Hola! 👋 Soy **ChichaBot**, tu asistente y manual de ayuda de **Chicha Barber Studio**.\n\nPuedo explicarte cómo:\n• 📅 Crear una reserva\n• 🛒 Comprar y usar el carrito\n• 💳 Finalizar un pago\n• ❓ Resolver dudas frecuentes\n\n¿En qué puedo ayudarte hoy?",
			}],
			system_prompt_extra="Manual de cliente",
		)
		self.assertEqual(request.session["chat"][-1], {"rol": "ia", "texto": "Respuesta al cliente"})
		contexto_mock.assert_called_once_with()


class ObtenerContextoAdminTests(SimpleTestCase):
	def test_usa_campos_y_relaciones_reales_de_los_modelos_admin(self):
		categoria = SimpleNamespace(nombre="Cuidado personal")
		marca = SimpleNamespace(nombre="Marca Uno", estado=True)
		detalle = SimpleNamespace(cantidad_actual=12, stock_min=5, stock_max=40)
		productos = QuerySetFalso([
			SimpleNamespace(
				nombre="Cera",
				precio_venta_contexto=Decimal("35000.00"),
				codigo_categoria=categoria,
				codigo_marca=marca,
				codigo_detalle_producto=detalle,
				estado=True,
			),
			SimpleNamespace(
				nombre="Producto sin relaciones",
				precio_venta_contexto=Decimal("5000.00"),
				codigo_categoria=None,
				codigo_marca=None,
				codigo_detalle_producto=None,
				estado=False,
			),
		])
		servicio = SimpleNamespace(
			nombre="Corte",
			precio=Decimal("20000.00"),
			duracion=30,
			estado=True,
		)
		promocion = SimpleNamespace(
			nombre="Promo de prueba",
			porcentaje_descuento=Decimal("15.00"),
			codigo_servicio=servicio,
			codigo_producto=productos[0],
			fecha_inicio=date(2000, 1, 1),
			fecha_fin=date(2000, 1, 31),
			estado=True,
		)

		with (
			patch("chat_ia.contexto_adm.Producto.objects.annotate", return_value=productos),
			patch("chat_ia.contexto_adm.Categoria.objects.all", return_value=QuerySetFalso([categoria])),
			patch("chat_ia.contexto_adm.Marca.objects.all", return_value=QuerySetFalso([marca])),
			patch("chat_ia.contexto_adm.Servicios.objects.all", return_value=QuerySetFalso([servicio])),
			patch("chat_ia.contexto_adm.Promocion.objects.select_related", return_value=QuerySetFalso([promocion])),
		):
			contexto = obtener_contexto_admin()

		self.assertIn("Cera", contexto)
		self.assertIn("Precio de venta: $ 35.000", contexto)
		self.assertIn("Categoría: Cuidado personal", contexto)
		self.assertIn("Marca: Marca Uno", contexto)
		self.assertIn("Existencias: 12 unidades (mínimo: 5, máximo: 40)", contexto)
		self.assertIn("Categoría: Sin categoría", contexto)
		self.assertIn("Marca: Sin marca", contexto)
		self.assertIn("Existencias: sin registro de existencias", contexto)
		self.assertIn("Producto sin relaciones", contexto)
		self.assertIn("Corte: $ 20.000 | Duración: 30 min | Estado: Activo", contexto)
		self.assertIn("en servicio Corte, producto Cera", contexto)
		self.assertIn("fuera del rango de fechas", contexto)
		self.assertIn(MANUAL_USUARIO_ADMINISTRADOR, contexto)


class ContextoBarberoTests(SimpleTestCase):
	def test_solo_consulta_y_entrega_las_citas_y_turnos_del_barbero(self):
		barbero = SimpleNamespace(rol="barbero")
		agenda = SimpleNamespace(
			fecha=date(2026, 1, 1),
			hora_inicio=time(11, 0),
			hora_fin=time(11, 30),
		)
		cita = SimpleNamespace(
			agenda=agenda,
			nombre_usuario="Cliente asignado",
			usuario=None,
			servicio=SimpleNamespace(nombre="Corte"),
			get_estado_display=lambda: "Confirmada",
		)
		hoy = date(2026, 1, 1)
		ahora = datetime(2026, 1, 1, 9, 0)

		with (
			patch("chat_ia.contexto_barbero.timezone.localdate", return_value=hoy),
			patch("chat_ia.contexto_barbero.timezone.localtime", return_value=ahora),
			patch(
				"chat_ia.contexto_barbero.Reserva.objects.filter",
				return_value=QuerySetFalso([cita]),
			) as reservas_mock,
			patch(
				"chat_ia.contexto_barbero.Agenda.objects.filter",
				return_value=QuerySetFalso([agenda]),
			) as agendas_mock,
		):
			contexto = obtener_contexto_barbero(barbero)

		self.assertIn("Cliente asignado", contexto)
		self.assertIn("Corte", contexto)
		self.assertIn("11:00-11:30", contexto)
		self.assertNotIn("DATOS DEL SISTEMA PARA ADMINISTRACIÓN", contexto)
		self.assertNotIn("Cera", contexto)
		reservas_mock.assert_called_once_with(
			agenda__profesional=barbero,
			agenda__fecha__range=(hoy, hoy + timedelta(days=30)),
			estado__in=("reservada", "confirmada"),
		)
		agendas_mock.assert_called_once_with(
			profesional=barbero,
			fecha__range=(hoy, hoy + timedelta(days=30)),
			estado="disponible",
		)


class ConstruirContextoDinamicoTests(SimpleTestCase):
	def construir_contexto_con_promocion(self, promocion):
		with (
			patch("chat_ia.views.Servicios.objects.filter", return_value=QuerySetFalso()),
			patch("chat_ia.views.Promocion.objects.filter", return_value=QuerySetFalso([promocion])),
			patch("chat_ia.views.Categoria.objects.all", return_value=QuerySetFalso()),
			patch("chat_ia.views.Producto.objects.filter", return_value=QuerySetFalso()),
		):
			return construir_contexto_dinamico()

	def test_contexto_incluye_promocion_de_servicio(self):
		promocion = SimpleNamespace(
			nombre="Corte promo",
			porcentaje_descuento=20,
			codigo_servicio=SimpleNamespace(nombre="Corte clásico"),
			codigo_producto=None,
			descripcion="Oferta de prueba",
		)

		contexto = self.construir_contexto_con_promocion(promocion)

		self.assertIn("descuento en el servicio Corte clásico", contexto)

	def test_contexto_incluye_promocion_de_producto(self):
		promocion = SimpleNamespace(
			nombre="Cera promo",
			porcentaje_descuento=15,
			codigo_servicio=None,
			codigo_producto=SimpleNamespace(nombre="Cera mate"),
			descripcion="Oferta de prueba",
		)

		contexto = self.construir_contexto_con_promocion(promocion)

		self.assertIn("descuento en el producto Cera mate", contexto)

	def test_contexto_acepta_promocion_sin_destino(self):
		promocion = SimpleNamespace(
			nombre="Promo general",
			porcentaje_descuento=10,
			codigo_servicio=None,
			codigo_producto=None,
			descripcion="Oferta de prueba",
		)

		contexto = self.construir_contexto_con_promocion(promocion)

		self.assertIn("descuento en servicios o productos", contexto)
		self.assertIn(MANUAL_USUARIO_CLIENTE, contexto)
