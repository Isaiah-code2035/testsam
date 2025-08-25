import json
import boto3
import os
import uuid
import logging
from decimal import Decimal
from datetime import datetime
from botocore.exceptions import ClientError
from botocore.config import Config

# logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# boto3 with retries
config = Config(
    retries={
        'max_attempts': 3,
        'mode': 'adaptive'
    }
)

dynamodb = boto3.resource('dynamodb', config=config)
table = dynamodb.Table(os.environ['DYNAMODB_TABLE'])

def validate_tms_data(data):
    """Validate required TMS data fields"""
    required_fields = ['component_id', 'module_type', 'truck_model', 'assembly_status', 'traton_brand']
    missing_fields = [field for field in required_fields if field not in data or not data[field]]
    
    if missing_fields:
        return False, f"Missing required fields: {', '.join(missing_fields)}"
    
    # Validate traton_brand
    valid_brands = ['MAN', 'Scania', 'Navistar', 'Volkswagen Truck & Bus']
    if data['traton_brand'] not in valid_brands:
        return False, f"Invalid traton_brand. Must be one of: {', '.join(valid_brands)}"
    
    return True, None

def lambda_handler(event, context):
    correlation_id = context.aws_request_id
    
    try:
        logger.info(f"[{correlation_id}] Processing request", extra={"correlation_id": correlation_id})
        
        if event['httpMethod'] != 'POST':
            logger.warning(f"[{correlation_id}] Method not allowed: {event['httpMethod']}")
            return {
                'statusCode': 405,
                'headers': {'Content-Type': 'application/json'},
                'body': json.dumps({'error': 'Method not allowed', 'correlation_id': correlation_id})
            }
        
        if not event.get('body'):
            logger.error(f"[{correlation_id}] Empty request body")
            return {
                'statusCode': 400,
                'headers': {'Content-Type': 'application/json'},
                'body': json.dumps({'error': 'Request body is required', 'correlation_id': correlation_id})
            }
        
        body = json.loads(event['body'])
        
        # Validate TMS data
        is_valid, validation_error = validate_tms_data(body)
        if not is_valid:
            logger.error(f"[{correlation_id}] Validation failed: {validation_error}")
            return {
                'statusCode': 400,
                'headers': {'Content-Type': 'application/json'},
                'body': json.dumps({'error': validation_error, 'correlation_id': correlation_id})
            }
        
        # Convert the floats to Decimal for DynamoDB
        def convert_floats(obj):
            if isinstance(obj, list):
                return [convert_floats(item) for item in obj]
            elif isinstance(obj, dict):
                return {key: convert_floats(value) for key, value in obj.items()}
            elif isinstance(obj, float):
                return Decimal(str(obj))
            else:
                return obj
        
        converted_body = convert_floats(body)
        
        item_id = str(uuid.uuid4())
        item = {
            'id': item_id,
            'data': converted_body,
            'timestamp': datetime.utcnow().isoformat(),
            'ttl': int((datetime.utcnow().timestamp() + 86400 * 365)),
            'correlation_id': correlation_id
        }
        
        table.put_item(Item=item)
        
        logger.info(f"[{correlation_id}] Data stored successfully with ID: {item_id}")
        
        return {
            'statusCode': 201,
            'headers': {'Content-Type': 'application/json'},
            'body': json.dumps({
                'message': 'Data stored successfully',
                'id': item_id,
                'correlation_id': correlation_id
            })
        }
        
    except json.JSONDecodeError as e:
        logger.error(f"[{correlation_id}] Invalid JSON format: {str(e)}")
        return {
            'statusCode': 400,
            'headers': {'Content-Type': 'application/json'},
            'body': json.dumps({'error': 'Invalid JSON format', 'correlation_id': correlation_id})
        }
    except ClientError as e:
        error_code = e.response['Error']['Code']
        logger.error(f"[{correlation_id}] AWS error: {error_code} - {str(e)}")
        return {
            'statusCode': 500,
            'headers': {'Content-Type': 'application/json'},
            'body': json.dumps({'error': f'Database error: {error_code}', 'correlation_id': correlation_id})
        }
    except Exception as e:
        logger.error(f"[{correlation_id}] Unexpected error: {type(e).__name__} - {str(e)}")
        return {
            'statusCode': 500,
            'headers': {'Content-Type': 'application/json'},
            'body': json.dumps({'error': 'Internal server error', 'correlation_id': correlation_id})
        }