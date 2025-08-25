import json
import boto3
import os
import logging
from datetime import datetime, timedelta
from botocore.exceptions import ClientError
from botocore.config import Config

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Configure boto3 with retries
config = Config(
    retries={
        'max_attempts': 3,
        'mode': 'adaptive'
    }
)

dynamodb = boto3.resource('dynamodb', config=config)
s3 = boto3.client('s3', config=config)
table = dynamodb.Table(os.environ['DYNAMODB_TABLE'])
bucket_name = os.environ['S3_BUCKET']

def lambda_handler(event, context):
    correlation_id = context.aws_request_id
    
    try:
        logger.info(f"[{correlation_id}] Starting weekly summary generation")
        
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=7)
        
        logger.info(f"[{correlation_id}] Generating summary for period: {start_date} to {end_date}")
        
        response = table.scan(
            FilterExpression=boto3.dynamodb.conditions.Attr('timestamp').between(
                start_date.isoformat(),
                end_date.isoformat()
            )
        )
        
        total_items = response['Count']
        items = response.get('Items', [])
        
        # Handle pagination
        while 'LastEvaluatedKey' in response:
            logger.info(f"[{correlation_id}] Scanning next page of results")
            response = table.scan(
                FilterExpression=boto3.dynamodb.conditions.Attr('timestamp').between(
                    start_date.isoformat(),
                    end_date.isoformat()
                ),
                ExclusiveStartKey=response['LastEvaluatedKey']
            )
            total_items += response['Count']
            items.extend(response.get('Items', []))
        
        logger.info(f"[{correlation_id}] Found {total_items} items in date range")
        
        # Generate basic analytics
        brand_counts = {}
        module_type_counts = {}
        
        for item in items:
            data = item.get('data', {})
            brand = data.get('traton_brand')
            module_type = data.get('module_type')
            
            if brand:
                brand_counts[brand] = brand_counts.get(brand, 0) + 1
            if module_type:
                module_type_counts[module_type] = module_type_counts.get(module_type, 0) + 1
        
        summary = {
            'report_date': end_date.isoformat(),
            'period_start': start_date.isoformat(),
            'period_end': end_date.isoformat(),
            'total_items': total_items,
            'analytics': {
                'brand_distribution': brand_counts,
                'module_type_distribution': module_type_counts
            },
            'generated_at': datetime.utcnow().isoformat(),
            'correlation_id': correlation_id
        }
        
        file_name = f"weekly_summary_{end_date.strftime('%Y%m%d_%H%M%S')}.json"
        
        logger.info(f"[{correlation_id}] Uploading summary to S3: {file_name}")
        
        s3.put_object(
            Bucket=bucket_name,
            Key=file_name,
            Body=json.dumps(summary, indent=2, default=str),
            ContentType='application/json',
            Metadata={
                'correlation_id': correlation_id,
                'total_items': str(total_items)
            }
        )
        
        logger.info(f"[{correlation_id}] Weekly summary generated successfully")
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Weekly summary generated successfully',
                'file': file_name,
                'total_items': total_items,
                'analytics': {
                    'brands': len(brand_counts),
                    'module_types': len(module_type_counts)
                },
                'correlation_id': correlation_id
            })
        }
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        logger.error(f"[{correlation_id}] AWS error: {error_code} - {str(e)}")
        return {
            'statusCode': 500,
            'body': json.dumps({
                'error': f'AWS error: {error_code}',
                'correlation_id': correlation_id
            })
        }
    except Exception as e:
        logger.error(f"[{correlation_id}] Unexpected error: {type(e).__name__} - {str(e)}")
        return {
            'statusCode': 500,
            'body': json.dumps({
                'error': f'Internal error: {type(e).__name__}',
                'correlation_id': correlation_id
            })
        }