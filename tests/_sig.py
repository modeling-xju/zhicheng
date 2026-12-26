import inspect
import app.auth as a
import app.billing as b

for n in ['register_user', 'login_password', 'login_code', 'request_code', 'oauth_start', 'oauth_sandbox_page', 'admin_list_users', 'admin_update_user', 'self_user', 'public_user']:
    f = getattr(a, n)
    print('---', n, inspect.signature(f))
    print((f.__doc__ or '').strip()[:500])

for n in ['wallet', 'create_order', 'confirm_order_paid', 'list_api_keys', 'create_api_key', 'list_provider_keys', 'add_provider_key', 'get_ai_settings', 'set_ai_settings', 'admin_orders', 'admin_stats']:
    f = getattr(b, n)
    print('===', n, inspect.signature(f))
    print((f.__doc__ or '').strip()[:600])
